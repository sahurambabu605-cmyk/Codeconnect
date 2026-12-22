import io, os, re, tempfile, unittest
os.environ["CC_DATA"] = tempfile.mkdtemp()
import app as cc

H = {"X-CC": "1"}

class Flow(unittest.TestCase):
    def client(self, name):
        c = cc.app.test_client()
        r = c.post("/api/signup", json={"username": name, "email": f"{name}@x.io", "password": "password123"}, headers=H)
        self.assertEqual(r.status_code, 201, r.json)
        return c

    def test_flow(self):
        cc.app.config["TESTING"] = True
        a, b = self.client("alice"), self.client("bobby")
        pid = a.post("/api/posts", json={"content": "hi @bobby", "code": "print(1)", "language": "python"}, headers=H).json["id"]
        self.assertTrue(b.post(f"/api/posts/{pid}/like", json={}, headers=H).json["on"])
        self.assertTrue(b.post("/api/users/alice/follow", json={}, headers=H).json["on"])
        self.assertEqual(b.post(f"/api/posts/{pid}/comments", json={"content": "nice"}, headers=H).status_code, 201)
        self.assertEqual({n["kind"] for n in a.get("/api/notifications").json["notifications"]}, {"like", "follow", "comment"})
        self.assertEqual(b.get("/api/notifications").json["notifications"][0]["kind"], "mention")
        self.assertEqual(len(b.get("/api/posts?feed=following").json["posts"]), 1)
        self.assertEqual(b.delete(f"/api/posts/{pid}", headers=H).status_code, 403)
        self.assertEqual(a.post("/api/posts", json={"content": "x"}).status_code, 403)  # CSRF
        self.assertEqual(a.post("/api/posts", json={"content": "x", "link": "javascript:alert(1)"}, headers=H).status_code, 400)
        bad = a.post("/api/posts", data={"content": "x", "image": (io.BytesIO(b"<svg>"), "a.png")}, headers=H)
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(cc.app.test_client().get("/api/posts").status_code, 401)
        self.assertEqual(len(a.get("/api/posts?q=%25").json["posts"]), 0)

    def test_reset(self):
        cc.app.config["TESTING"] = True
        c, links = self.client("carol"), []
        original, cc.send_reset = cc.send_reset, lambda e, link: links.append(link)
        try:
            c.post("/api/forgot", json={"email": "carol@x.io"}, headers=H)
        finally:
            cc.send_reset = original
        token = links[0].split("/reset/")[1]
        data = {"token": token, "password": "newpassword1"}
        self.assertEqual(c.post("/api/reset", json=data, headers=H).status_code, 200)
        self.assertIsNone(c.get("/api/me").json["user"])  # old sessions are ended
        self.assertEqual(c.post("/api/reset", json=data, headers=H).status_code, 400)

if __name__ == "__main__":
    unittest.main()
