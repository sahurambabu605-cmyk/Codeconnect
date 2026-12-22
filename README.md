# CodeConnect

**Connect. Code. Collaborate.** A social network for developers with a built-in code editor.

## Run it
Needs Python 3.10+.

```bash
pip install -r requirements.txt
python app.py
```
Open http://localhost:5000. Data is stored in `data/` (SQLite and uploaded images).

## Features
- Sign up, log in, log out, password reset, unique usernames, profile photos
- Feed with posts, snippets, questions, images, likes, comments and replies, sharing, bookmarks
- Profiles, followers, projects, GitHub link and public repository list
- Explore and search, trending posts, popular languages
- Notifications for follows, likes, comments, replies and mentions
- Editor: JavaScript and HTML/CSS run in a browser sandbox. C, C++, Java and Python run on Judge0.

## Settings (environment variables)
| Name | Purpose |
|---|---|
| `SECRET_KEY` | Session signing key (generated in `data/` if unset) |
| `JUDGE0_URL`, `JUDGE0_TOKEN` | Code runner. Default is the public `https://ce.judge0.com`; use your own for production |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | Password reset email. Without `SMTP_HOST` the link prints in the server console |
| `CC_URL` | Public site address used in reset links |
| `CC_HTTPS=1` | Secure cookies when served over HTTPS |

## Before going public
`python app.py` is for development. Deploy with a production server (for example gunicorn) behind HTTPS.
The rate limiter is in memory, so it works per process.

## Not built yet
- GitHub account connection (OAuth) and direct IDE extension
- Developer communities
- Email verification
- Live (push) notifications

## Tests
```bash
python test_app.py
```
