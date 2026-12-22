"""CodeConnect: Flask + SQLite backend. Run with: python app.py"""
import hashlib, os, re, secrets, smtplib, sqlite3, time
from email.message import EmailMessage
from functools import wraps
from pathlib import Path

import requests
from flask import Flask, abort, g, jsonify, request, send_from_directory, session
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

BASE = Path(__file__).parent
DATA = Path(os.environ.get("CC_DATA", BASE / "data"))
UPLOADS = DATA / "uploads"
UPLOADS.mkdir(parents=True, exist_ok=True)
DB = DATA / "codeconnect.db"

def secret_key():
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    f = DATA / "secret_key"
    if not f.exists():
        f.write_text(secrets.token_hex(32))
        f.chmod(0o600)
    return f.read_text()

app = Flask(__name__, static_folder=str(BASE / "static"), static_url_path="/static")
app.config.update(
    SECRET_KEY=secret_key(),
    MAX_CONTENT_LENGTH=4 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.environ.get("CC_HTTPS") == "1",
)

# Behind a hosting proxy, read the real client address (used by the rate limiter).
if os.environ.get("TRUST_PROXY") == "1":
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL COLLATE NOCASE,
  email TEXT UNIQUE NOT NULL COLLATE NOCASE, password TEXT NOT NULL,
  session_version INTEGER NOT NULL DEFAULT 0, avatar TEXT DEFAULT '',
  bio TEXT DEFAULT '', languages TEXT DEFAULT '', skills TEXT DEFAULT '',
  github TEXT DEFAULT '', achievements TEXT DEFAULT '', created INTEGER);
CREATE TABLE IF NOT EXISTS posts(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  kind TEXT NOT NULL, content TEXT NOT NULL, code TEXT DEFAULT '',
  language TEXT DEFAULT '', image TEXT DEFAULT '', link TEXT DEFAULT '', created INTEGER);
CREATE TABLE IF NOT EXISTS likes(user_id INTEGER REFERENCES users ON DELETE CASCADE,
  post_id INTEGER REFERENCES posts ON DELETE CASCADE, PRIMARY KEY(user_id,post_id));
CREATE TABLE IF NOT EXISTS bookmarks(user_id INTEGER REFERENCES users ON DELETE CASCADE,
  post_id INTEGER REFERENCES posts ON DELETE CASCADE, PRIMARY KEY(user_id,post_id));
CREATE TABLE IF NOT EXISTS follows(follower INTEGER REFERENCES users ON DELETE CASCADE,
  followee INTEGER REFERENCES users ON DELETE CASCADE, PRIMARY KEY(follower,followee));
CREATE TABLE IF NOT EXISTS comments(
  id INTEGER PRIMARY KEY, post_id INTEGER NOT NULL REFERENCES posts ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  parent_id INTEGER REFERENCES comments ON DELETE CASCADE, content TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS projects(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  title TEXT, description TEXT, url TEXT, tags TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS snippets(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  title TEXT, language TEXT, code TEXT, created INTEGER);
CREATE TABLE IF NOT EXISTS notifications(
  id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  actor_id INTEGER NOT NULL REFERENCES users ON DELETE CASCADE,
  kind TEXT, post_id INTEGER REFERENCES posts ON DELETE CASCADE,
  is_read INTEGER DEFAULT 0, created INTEGER);
CREATE TABLE IF NOT EXISTS resets(token_hash TEXT PRIMARY KEY,
  user_id INTEGER REFERENCES users ON DELETE CASCADE, expires INTEGER);
"""

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB, timeout=10)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys=ON")
    return g.db

@app.teardown_appcontext
def close_db(_):
    if "db" in g:
        g.db.close()

with sqlite3.connect(DB) as c:
    c.executescript(SCHEMA)

def q(sql, *args):
    return [dict(r) for r in db().execute(sql, args)]

def one(sql, *args):
    r = db().execute(sql, args).fetchone()
    return dict(r) if r else None

def run_sql(sql, *args):
    cur = db().execute(sql, args)
    db().commit()
    return cur

def now():
    return int(time.time())

# ---------- security ----------
_hits = {}

def limit(name, count, seconds):
    """Simple in-memory rate limit per client address."""
    if app.config.get("TESTING"):
        return
    key, t = (name, request.remote_addr), time.time()
    recent = [x for x in _hits.get(key, []) if t - x < seconds]
    if len(recent) >= count:
        abort(429, "Too many requests. Please wait a little and try again.")
    _hits[key] = recent + [t]

@app.before_request
def csrf_guard():
    # Cross-site forms cannot set custom headers, and no CORS is allowed.
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("X-CC") != "1":
        abort(403, "Missing request header.")

@app.after_request
def headers(resp):
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Referrer-Policy"] = "same-origin"
    return resp

@app.errorhandler(400)
@app.errorhandler(401)
@app.errorhandler(403)
@app.errorhandler(404)
@app.errorhandler(409)
@app.errorhandler(413)
@app.errorhandler(429)
@app.errorhandler(502)
def api_error(e):
    return jsonify(error=e.description), e.code

def current_user():
    u = one("SELECT * FROM users WHERE id=?", session.get("uid"))
    if u and u["session_version"] == session.get("sv"):
        return u
    return None

def login_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        g.user = current_user()
        if not g.user:
            abort(401, "Please log in.")
        return fn(*a, **kw)
    return wrapper

def body():
    data = request.get_json(silent=True) if request.is_json else request.form.to_dict()
    if not isinstance(data, dict):
        abort(400, "Invalid request.")
    return data

def text(data, key, max_len, required=False):
    v = data.get(key) or ""
    if not isinstance(v, str):
        abort(400, f"{key} must be text.")
    v = v.strip("\n") if key == "code" else v.strip()
    if required and not v.strip():
        abort(400, f"{key} is required.")
    if len(v) > max_len:
        abort(400, f"{key} is too long (max {max_len} characters).")
    return v

def url(data, key):
    v = text(data, key, 300)
    if v and not re.match(r"^https?://[^\s]+$", v):
        abort(400, f"{key} must start with http:// or https://")
    return v

def save_image(field):
    f = request.files.get(field)
    if not f or not f.filename:
        return ""
    head = f.stream.read(12)
    f.stream.seek(0)
    ext = ("png" if head.startswith(b"\x89PNG\r\n\x1a\n") else
           "jpg" if head.startswith(b"\xff\xd8\xff") else
           "gif" if head[:6] in (b"GIF87a", b"GIF89a") else
           "webp" if head[:4] == b"RIFF" and head[8:] == b"WEBP" else None)
    if not ext:
        abort(400, "Only PNG, JPG, GIF or WebP images are allowed.")
    name = f"{secrets.token_hex(16)}.{ext}"
    f.save(UPLOADS / name)
    return "/uploads/" + name

def delete_upload(path):
    if path:
        (UPLOADS / Path(path).name).unlink(missing_ok=True)

def notify(user_id, kind, post_id=None):
    if user_id != g.user["id"]:
        run_sql("INSERT INTO notifications(user_id,actor_id,kind,post_id,created) VALUES(?,?,?,?,?)",
                user_id, g.user["id"], kind, post_id, now())

def notify_mentions(content, post_id, skip=()):
    for name in set(re.findall(r"(?<![\w@])@([A-Za-z0-9_]{3,20})", content)):
        u = one("SELECT id FROM users WHERE username=?", name)
        if u and u["id"] not in skip:
            notify(u["id"], "mention", post_id)

# ---------- auth ----------
def start_session(u):
    session.clear()
    session["uid"], session["sv"] = u["id"], u["session_version"]

def password_of(data):
    p = data.get("password")
    if not isinstance(p, str) or not 8 <= len(p) <= 128:
        abort(400, "Password must be 8 to 128 characters.")
    return p

@app.post("/api/signup")
def signup():
    limit("signup", 10, 3600)
    d = body()
    username, email = text(d, "username", 20, True), text(d, "email", 120, True).lower()
    if not re.fullmatch(r"[A-Za-z0-9_]{3,20}", username):
        abort(400, "Username: 3-20 letters, numbers or underscores.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        abort(400, "Enter a valid email address.")
    pw = generate_password_hash(password_of(d))
    try:
        cur = run_sql("INSERT INTO users(username,email,password,created) VALUES(?,?,?,?)",
                      username, email, pw, now())
    except sqlite3.IntegrityError:
        abort(409, "That username or email is already registered.")
    start_session(one("SELECT * FROM users WHERE id=?", cur.lastrowid))
    return jsonify(ok=True), 201

@app.post("/api/login")
def login():
    limit("login", 10, 300)
    d = body()
    u = one("SELECT * FROM users WHERE email=?", text(d, "email", 120, True))
    if not u or not check_password_hash(u["password"], str(d.get("password", ""))):
        abort(401, "Wrong email or password.")
    start_session(u)
    return jsonify(ok=True)

@app.post("/api/logout")
def logout():
    session.clear()
    return jsonify(ok=True)

def send_reset(email, link):
    host = os.environ.get("SMTP_HOST")
    if not host:
        print(f"[dev] Password reset link for {email}: {link}", flush=True)
        return
    m = EmailMessage()
    m["Subject"], m["To"] = "Reset your CodeConnect password", email
    m["From"] = os.environ.get("SMTP_FROM", os.environ.get("SMTP_USER", ""))
    m.set_content(f"Reset your password (valid for 30 minutes):\n{link}\n")
    with smtplib.SMTP(host, int(os.environ.get("SMTP_PORT", 587)), timeout=15) as s:
        s.starttls()
        if os.environ.get("SMTP_USER"):
            s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        s.send_message(m)

@app.post("/api/forgot")
def forgot():
    limit("forgot", 5, 3600)
    u = one("SELECT * FROM users WHERE email=?", text(body(), "email", 120, True))
    if u:
        token = secrets.token_urlsafe(32)
        run_sql("INSERT INTO resets VALUES(?,?,?)",
                hashlib.sha256(token.encode()).hexdigest(), u["id"], now() + 1800)
        base = os.environ.get("CC_URL") or os.environ.get("RENDER_EXTERNAL_URL") or "http://localhost:5000"  # never trust the Host header
        try:
            send_reset(u["email"], f"{base}/#/reset/{token}")
        except (OSError, smtplib.SMTPException) as e:
            app.logger.error("Reset email failed: %s", e)
    return jsonify(ok=True)  # same answer whether or not the account exists

@app.post("/api/reset")
def reset():
    limit("reset", 10, 3600)
    d = body()
    h = hashlib.sha256(text(d, "token", 100, True).encode()).hexdigest()
    r = one("SELECT * FROM resets WHERE token_hash=? AND expires>?", h, now())
    if not r:
        abort(400, "This reset link is invalid or has expired.")
    run_sql("UPDATE users SET password=?, session_version=session_version+1 WHERE id=?",
            generate_password_hash(password_of(d)), r["user_id"])
    run_sql("DELETE FROM resets WHERE user_id=?", r["user_id"])
    return jsonify(ok=True)

# ---------- users ----------
def public_user(u, viewer):
    out = {k: u[k] for k in ("id", "username", "avatar", "bio", "languages", "skills",
                             "github", "achievements", "created")}
    out["followers"] = one("SELECT COUNT(*) n FROM follows WHERE followee=?", u["id"])["n"]
    out["following"] = one("SELECT COUNT(*) n FROM follows WHERE follower=?", u["id"])["n"]
    out["is_following"] = bool(one("SELECT 1 x FROM follows WHERE follower=? AND followee=?",
                                   viewer, u["id"]))
    return out

def find_user(username):
    return one("SELECT * FROM users WHERE username=?", username) or abort(404, "User not found.")

@app.get("/api/me")
def me():
    u = current_user()
    if not u:
        return jsonify(user=None)
    out = public_user(u, u["id"])
    out["email"] = u["email"]
    out["unread"] = one("SELECT COUNT(*) n FROM notifications WHERE user_id=? AND is_read=0", u["id"])["n"]
    return jsonify(user=out)

@app.post("/api/me")
@login_required
def edit_me():
    d, u = body(), g.user
    fields = {k: text(d, k, n) if k in d else u[k] for k, n in
              (("bio", 500), ("languages", 200), ("skills", 300), ("achievements", 500))}
    fields["github"] = url(d, "github") if "github" in d else u["github"]
    if fields["github"] and not re.match(r"^https://github\.com/[\w-]+/?$", fields["github"]):
        abort(400, "GitHub link must look like https://github.com/yourname")
    avatar = save_image("avatar")
    if avatar:
        delete_upload(u["avatar"])
    fields["avatar"] = avatar or u["avatar"]
    run_sql(f"UPDATE users SET {','.join(k + '=?' for k in fields)} WHERE id=?",
            *fields.values(), u["id"])
    return jsonify(ok=True)

@app.get("/api/users/<username>")
@login_required
def profile(username):
    return jsonify(user=public_user(find_user(username), g.user["id"]))

@app.get("/api/users/<username>/<any(followers,following):which>")
@login_required
def connections(username, which):
    u = find_user(username)
    mine, other = ("followee", "follower") if which == "followers" else ("follower", "followee")
    return jsonify(users=q(f"SELECT username,avatar,bio FROM follows f JOIN users u ON u.id=f.{other} "
                           f"WHERE f.{mine}=?", u["id"]))

@app.post("/api/users/<username>/follow")
@login_required
def follow(username):
    u = find_user(username)
    if u["id"] == g.user["id"]:
        abort(400, "You cannot follow yourself.")
    if run_sql("DELETE FROM follows WHERE follower=? AND followee=?", g.user["id"], u["id"]).rowcount:
        return jsonify(on=False)
    run_sql("INSERT OR IGNORE INTO follows VALUES(?,?)", g.user["id"], u["id"])
    if not one("SELECT 1 x FROM notifications WHERE user_id=? AND actor_id=? AND kind='follow' AND is_read=0",
               u["id"], g.user["id"]):
        notify(u["id"], "follow")
    return jsonify(on=True)

# ---------- posts ----------
def like_escape(s):
    return "%" + s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"

def post_query(where="1", args=(), order="p.id DESC", limit_n=30, offset=0):
    uid = g.user["id"]
    return q(f"""SELECT p.*, u.username, u.avatar,
      (SELECT COUNT(*) FROM likes WHERE post_id=p.id) likes,
      (SELECT COUNT(*) FROM comments WHERE post_id=p.id) comments,
      EXISTS(SELECT 1 FROM likes WHERE post_id=p.id AND user_id=?) liked,
      EXISTS(SELECT 1 FROM bookmarks WHERE post_id=p.id AND user_id=?) bookmarked
      FROM posts p JOIN users u ON u.id=p.user_id WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?""",
             uid, uid, *args, limit_n, offset)

@app.get("/api/posts")
@login_required
def feed():
    where, args, order = ["1"], [], "p.id DESC"
    a = request.args
    if a.get("feed") == "following":
        where.append("(p.user_id=? OR p.user_id IN (SELECT followee FROM follows WHERE follower=?))")
        args += [g.user["id"]] * 2
    if a.get("user"):
        where.append("u.username=?"); args.append(a["user"])
    if a.get("saved"):
        where.append("p.id IN (SELECT post_id FROM bookmarks WHERE user_id=?)"); args.append(g.user["id"])
    if a.get("kind"):
        where.append("p.kind=?"); args.append(a["kind"])
    if a.get("language"):
        where.append("p.language=?"); args.append(a["language"])
    if a.get("q"):
        where.append("(p.content LIKE ? ESCAPE '\\' OR p.code LIKE ? ESCAPE '\\' OR p.language LIKE ? ESCAPE '\\')")
        args += [like_escape(a["q"])] * 3
    if a.get("sort") == "trending":
        where.append("p.created>?"); args.append(now() - 7 * 86400)
        order = "likes + 2*comments DESC, p.id DESC"
    offset = max(a.get("offset", 0, type=int), 0)
    return jsonify(posts=post_query(" AND ".join(where), args, order, 30, offset))

@app.post("/api/posts")
@login_required
def create_post():
    limit("post", 30, 600)
    d = body()
    kind = d.get("kind") or "post"
    if kind not in ("post", "snippet", "project", "question"):
        abort(400, "Unknown post type.")
    content, code = text(d, "content", 5000, True), text(d, "code", 20000)
    language, link = text(d, "language", 30), url(d, "link")
    image = save_image("image")
    pid = run_sql("INSERT INTO posts(user_id,kind,content,code,language,image,link,created) VALUES(?,?,?,?,?,?,?,?)",
                  g.user["id"], kind, content, code, language, image, link, now()).lastrowid
    notify_mentions(content, pid)
    return jsonify(id=pid), 201

def find_post(pid):
    return one("SELECT * FROM posts WHERE id=?", pid) or abort(404, "Post not found.")

@app.get("/api/posts/<int:pid>")
@login_required
def get_post(pid):
    find_post(pid)
    comments = q("SELECT c.*, u.username, u.avatar FROM comments c JOIN users u ON u.id=c.user_id "
                 "WHERE post_id=? ORDER BY c.id", pid)
    return jsonify(post=post_query("p.id=?", [pid])[0], comments=comments)

@app.delete("/api/posts/<int:pid>")
@login_required
def delete_post(pid):
    p = find_post(pid)
    if p["user_id"] != g.user["id"]:
        abort(403, "You can only delete your own posts.")
    run_sql("DELETE FROM posts WHERE id=?", pid)
    delete_upload(p["image"])
    return jsonify(ok=True)

@app.post("/api/posts/<int:pid>/<any(like,bookmark):what>")
@login_required
def toggle(pid, what):
    p, table = find_post(pid), what + "s"
    if run_sql(f"DELETE FROM {table} WHERE user_id=? AND post_id=?", g.user["id"], pid).rowcount:
        return jsonify(on=False)
    run_sql(f"INSERT OR IGNORE INTO {table} VALUES(?,?)", g.user["id"], pid)
    if what == "like" and not one("SELECT 1 x FROM notifications WHERE actor_id=? AND post_id=? AND kind='like'",
                                  g.user["id"], pid):
        notify(p["user_id"], "like", pid)
    return jsonify(on=True)

@app.post("/api/posts/<int:pid>/comments")
@login_required
def comment(pid):
    limit("comment", 60, 600)
    p, d = find_post(pid), body()
    content = text(d, "content", 2000, True)
    parent, told = None, set()
    if d.get("parent_id"):
        parent = one("SELECT * FROM comments WHERE id=? AND post_id=?", d["parent_id"], pid) or abort(400, "Bad reply target.")
    run_sql("INSERT INTO comments(post_id,user_id,parent_id,content,created) VALUES(?,?,?,?,?)",
            pid, g.user["id"], parent["id"] if parent else None, content, now())
    if parent:
        notify(parent["user_id"], "reply", pid); told.add(parent["user_id"])
    if p["user_id"] not in told:
        notify(p["user_id"], "comment", pid); told.add(p["user_id"])
    notify_mentions(content, pid, told)
    return jsonify(ok=True), 201

# ---------- explore, projects, snippets, notifications ----------
@app.get("/api/explore")
@login_required
def explore():
    term = like_escape(request.args.get("q", ""))
    return jsonify(
        users=q("SELECT username,avatar,bio,languages FROM users WHERE username LIKE ? ESCAPE '\\' "
                "OR skills LIKE ? ESCAPE '\\' OR languages LIKE ? ESCAPE '\\' ORDER BY id DESC LIMIT 8", term, term, term),
        languages=q("SELECT language, COUNT(*) n FROM posts WHERE language!='' GROUP BY language ORDER BY n DESC LIMIT 8"))

@app.get("/api/projects")
@login_required
def projects():
    term = like_escape(request.args.get("q", ""))
    where = "(title LIKE ? ESCAPE '\\' OR description LIKE ? ESCAPE '\\' OR tags LIKE ? ESCAPE '\\')"
    args = [term] * 3
    if request.args.get("user"):
        where += " AND u.username=?"; args.append(request.args["user"])
    return jsonify(projects=q(f"SELECT p.*,u.username FROM projects p JOIN users u ON u.id=p.user_id "
                              f"WHERE {where} ORDER BY p.id DESC LIMIT 60", *args))

@app.post("/api/projects")
@login_required
def add_project():
    d = body()
    run_sql("INSERT INTO projects(user_id,title,description,url,tags,created) VALUES(?,?,?,?,?,?)",
            g.user["id"], text(d, "title", 100, True), text(d, "description", 1000, True),
            url(d, "url"), text(d, "tags", 150), now())
    return jsonify(ok=True), 201

@app.get("/api/snippets")
@login_required
def snippets():
    return jsonify(snippets=q("SELECT * FROM snippets WHERE user_id=? ORDER BY id DESC", g.user["id"]))

@app.post("/api/snippets")
@login_required
def add_snippet():
    d = body()
    run_sql("INSERT INTO snippets(user_id,title,language,code,created) VALUES(?,?,?,?,?)",
            g.user["id"], text(d, "title", 100, True), text(d, "language", 30, True),
            text(d, "code", 20000, True), now())
    return jsonify(ok=True), 201

@app.delete("/api/<any(projects,snippets):table>/<int:item>")
@login_required
def delete_item(table, item):
    if not run_sql(f"DELETE FROM {table} WHERE id=? AND user_id=?", item, g.user["id"]).rowcount:
        abort(404, "Not found.")
    return jsonify(ok=True)

@app.get("/api/notifications")
@login_required
def notifications():
    items = q("SELECT n.*,u.username,u.avatar FROM notifications n JOIN users u ON u.id=n.actor_id "
              "WHERE n.user_id=? ORDER BY n.id DESC LIMIT 50", g.user["id"])
    run_sql("UPDATE notifications SET is_read=1 WHERE user_id=?", g.user["id"])
    return jsonify(notifications=items)

# ---------- code execution (always on a separate sandbox service) ----------
JUDGE0_URL = os.environ.get("JUDGE0_URL", "https://ce.judge0.com").rstrip("/")
LANG_IDS = {"c": 50, "cpp": 54, "java": 62, "python": 71}

@app.post("/api/run")
@login_required
def run_code():
    limit("run", 20, 60)
    d = body()
    lang = d.get("language")
    if lang not in LANG_IDS:
        abort(400, "This language is not run on the server.")
    payload = {"language_id": LANG_IDS[lang], "source_code": text(d, "code", 20000, True),
               "stdin": text(d, "stdin", 5000), "cpu_time_limit": 5}
    headers_ = {"X-Auth-Token": os.environ["JUDGE0_TOKEN"]} if os.environ.get("JUDGE0_TOKEN") else {}
    try:
        r = requests.post(f"{JUDGE0_URL}/submissions?base64_encoded=false&wait=true",
                          json=payload, headers=headers_, timeout=30)
        r.raise_for_status()
        out = r.json()
    except (requests.RequestException, ValueError):
        abort(502, "The code runner is unavailable right now. Try again, or set JUDGE0_URL to your own instance.")
    return jsonify(stdout=out.get("stdout") or "",
                   stderr=(out.get("compile_output") or "") + (out.get("stderr") or "") + (out.get("message") or ""),
                   status=(out.get("status") or {}).get("description", "Unknown"))

@app.get("/uploads/<name>")
def uploads(name):
    return send_from_directory(UPLOADS, name)

@app.get("/healthz")
def health():
    db().execute("SELECT 1")
    return jsonify(ok=True)

@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")

if __name__ == "__main__":
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 5000)))
