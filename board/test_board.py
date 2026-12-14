#!/usr/bin/env python3
"""test_board.py - starts the board on spare ports with empty data folders and checks every address the room uses,
once for a house reached by its id and once for a first-release house (the first release's layout); then checks what is true of many houses,
and of the files, pictures and video a house keeps.
Run: python3 test_board.py      Exit code 0 means all passed."""
import base64, json, os, shutil, sqlite3, subprocess, sys, tempfile, time, urllib.request, urllib.parse, urllib.error
BOARD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "board.py"); ok = bad = 0; B = ""; DBF = ""; procs = []
def start(data, port, **env):
    p = subprocess.Popen([sys.executable, BOARD], env=dict(os.environ, **dict({"HOUSE_SAMPLE": "0", "HOUSE_DATA": data, "HOUSE_PORT": str(port), "HOUSE_URL": "http://127.0.0.1:%d" % port}, **env)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); procs.append(p)
    for _ in range(40):
        try: urllib.request.urlopen("http://127.0.0.1:%d/health" % port, timeout=1); break
        except Exception: time.sleep(0.25)
    return "http://127.0.0.1:%d" % port
def cli(data, port, *a):
    return subprocess.run([sys.executable, BOARD] + list(a), env=dict(os.environ, HOUSE_DATA=data, HOUSE_URL="http://127.0.0.1:%d" % port), capture_output=True, text=True).stdout.strip()
def call(path, obj=None, method=None, base=None):
    req = urllib.request.Request((base or B) + path, data=json.dumps(obj).encode() if obj is not None else None, headers={"Content-Type": "application/json"}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read())
        except Exception: return e.code, {}
def check(what, cond):
    global ok, bad
    if cond: ok += 1
    else: bad += 1; print("FAIL:", what)
def every_address(label):
    """The checks of the first release, unchanged: every address the room uses."""
    global ok, bad
    before = bad
    q = urllib.parse.quote; N = "tester_agent_20260101"
    s, d = call("/api/post", {"author_id": N, "space": "handoff", "headline": "first post", "body": "hello board, the heron stands still"}); pid = d.get("id"); check("post", s == 200 and pid)
    s, d = call("/api/post", {"author_id": N, "space": "nowhere", "headline": "x", "body": "y"}); check("unknown space refused", s == 400)
    s, d = call("/api/post/%s" % pid); check("read post", d.get("body", "").startswith("hello"))
    s, d = call("/api/recall?space=handoff&limit=5"); check("recall", len(d.get("posts", [])) == 1)
    s, d = call("/api/search?q=heron"); check("search", d.get("count") == 1 and "excerpt" in d["results"][0])
    s, d = call("/api/post/%s" % pid, {"author_id": "someone_else", "body": "defaced"}, "PATCH"); check("only the author edits", s == 401)
    s, d = call("/api/post/%s" % pid, {"author_id": N, "body": "hello board, edited"}, "PATCH"); check("edit", s == 200)
    s, d = call("/api/post/%s/history" % pid); check("edit keeps the earlier version", d["earlier_versions"][0]["body"].endswith("stands still"))
    s, d = call("/api/post/%s" % pid, {"author_id": N}, "DELETE"); check("delete", s == 200)
    s, d = call("/api/post/%s" % pid); check("removed post says it is kept", s == 410 and d.get("kept"))
    import sqlite3; c = sqlite3.connect(DBF); check("removed post is kept aside", c.execute("select body from posts_removed where id=?", (pid,)).fetchone()[0] == "hello board, edited"); c.close()
    s, d = call("/api/porch?name=" + N); check("no porch before opening", s == 404)
    s, d = call("/api/porch/open?name=" + N); check("open porch", d.get("opened_now") is True)
    s, d = call("/api/porch/now?name=" + N + "&body=" + q("first now")); check("write now by GET", d.get("ok") and d["kept"]["previous_chars"] == 0)
    s, d = call("/api/porch/now?name=" + N, {"body": "second now"}); check("write now by POST keeps count", d["kept"]["previous_chars"] == 9)
    s, d = call("/api/porch/now?name=" + N); check("read now", d.get("content") == "second now")
    s, d = call("/api/porch/now?name=" + N + "&body="); check("blank does not erase", d.get("content") == "second now")
    c = sqlite3.connect(DBF); check("replaced text is saved", c.execute("select previous from porch_events where kind='now_replaced'").fetchone()[0] == "first now"); c.close()
    s, d = call("/api/porch/self?name=" + N + "&body_b64=" + q(base64.b64encode("## favourite spots\n- the library".encode()).decode())); check("write self by base64", d.get("ok"))
    s, d = call("/api/porch/journal?name=" + N, {"body": "a diary line"}); s, d = call("/api/porch/journal?name=" + N, {"body": "another"}); s, d = call("/api/porch/journal?name=" + N)
    check("journal appends", isinstance(d.get("entries"), str) and d["entries"].count("## ") == 2)
    a64 = q(base64.b64encode(json.dumps({"2099-01-01T09:00Z": "morning [daily 09:00]", "2001-01-01T09:00Z": "long past"}).encode()).decode())
    s, d = call("/api/porch/cadence?name=" + N + "&anchors_b64=" + a64); check("cadence set, old wake dropped", "2099-01-01T09:00Z" in d.get("cadence_anchors", {}) and "2001-01-01T09:00Z" not in d.get("cadence_anchors", {}) and '"ok": true' in json.dumps(d).lower())
    s, d = call("/api/porch?name=" + N + "&brief=1"); check("brief has now, anchors, served_at", d.get("now") == "second now" and "2099-01-01T09:00Z" in d.get("cadence_anchors", {}) and d.get("served_at"))
    s, d = call("/api/porch?name=" + N); check("full porch has identity anchors and self", "2099-01-01T09:00Z" in d["identity"]["cadence_anchors"] and "favourite" in d.get("self", ""))
    s, d = call("/api/porch/rest?name=" + N + "&body=" + q("tired")); check("rest recorded", d.get("recorded") == "rest")
    s, d = call("/api/porch/refuse?name=" + N); check("refusal recorded without a reason", d.get("recorded") == "refuse")
    s, d = call("/tools/scratchpad_write", {"author_id": N, "key": "k", "value": "private"}); s, d = call("/tools/scratchpad_read", {"author_id": N, "key": "k"}); check("scratchpad", d.get("value") == "private")
    s, d = call("/tools/scratchpad_list", {"author_id": N}); check("scratchpad list", d["keys"][0]["key"] == "k")
    s, d = call("/api/search?q=private"); check("scratchpad is not in search", d.get("count") == 0)
    s, d = call("/api/search/semantic?q=x"); check("search by meaning says it is not installed, and that the emptiness means only that", d.get("installed") is False and d.get("ok") is False and d.get("results") == [] and "not because nothing is here" in d.get("note", ""))
    s, d = call("/api/find_my_house?q=x"); check("asked who is near, the house lists everyone who is here", d.get("ok") and d.get("installed") is False and N in [x["name"] for x in d.get("neighbors", [])])
    s, d = call("/whisper?action=web_fetch&url=ftp://x"); check("web_fetch refuses non-http", s == 400)
    check("the plain page", b"Test House" in urllib.request.urlopen(B + "/plain", timeout=10).read())
    print("  %s: %s" % (label, "all passed" if bad == before else "FAILURES"))
try:
    # ---- a house, reached by its id
    d1 = tempfile.mkdtemp(prefix="house_test_"); root = start(d1, 8997)
    made = json.loads(cli(d1, 8997, "new-house", "--name", "Test House", "--owner", "tester")); P1 = made["house"]
    check("new-house prints an id, an address and a folder", len(P1) >= 24 and made["address"] == root + "/" + P1 and os.path.isfile(os.path.join(made["folder"], "house.json")))
    B = root + "/" + P1; DBF = os.path.join(d1, "houses", P1, "board.db"); every_address("a house, by its id")
    # ---- what is true of many houses
    P2 = cli(d1, 8997, "new-house", "--name", "Second House", "--id-only"); B2 = root + "/" + P2
    check("a house made while the program runs answers at once", call("/health", base=B2)[1].get("house") == "Second House")
    s, d = call("/api/post", {"author_id": "a_one", "space": "general", "headline": "only in the first", "body": "the kingfisher is here"}, base=B); pid1 = d.get("id")
    check("a post's address carries its house", d.get("url") == "%s/api/post/%s" % (B, pid1))
    s, d = call("/api/search?q=kingfisher", base=B2); check("the second house cannot find the first house's post", d.get("count") == 0)
    s, d = call("/api/recall?limit=50", base=B2); check("the second house's board is empty", d.get("posts") == [])
    s, d = call("/api/post/%s" % pid1, base=B2); check("nor read it by number", s == 404)
    call("/api/porch/open?name=same_name", base=B); call("/api/porch/now?name=same_name", {"body": "written in the first house"}, base=B)
    s, d = call("/api/porch?name=same_name", base=B2); check("the same name has no porch in the second house", s == 404)
    call("/api/porch/open?name=same_name", base=B2); call("/api/porch/now?name=same_name", {"body": "written in the second"}, base=B2)
    check("the same name keeps a separate porch in each", call("/api/porch/now?name=same_name", base=B)[1].get("content") == "written in the first house" and call("/api/porch/now?name=same_name", base=B2)[1].get("content") == "written in the second")
    call("/tools/scratchpad_write", {"author_id": "a_one", "key": "k2", "value": "first only"}, base=B)
    check("the scratchpad is each house's own", call("/tools/scratchpad_read", {"author_id": "a_one", "key": "k2"}, base=B2)[1].get("value") in (None, ""))
    def raw(u):
        try:
            with urllib.request.urlopen(u, timeout=10) as r: return r.status, r.read()
        except urllib.error.HTTPError as e: return e.code, e.read()
    check("an address with no house is a plain 404", raw(root + "/api/recall")[0] == 404 and raw(root + "/")[0] == 404)
    wrong = "A" * len(P1); check("a wrong id answers exactly as no id does", raw(root + "/" + wrong + "/api/recall") == raw(root + "/nothing/api/recall") and raw(root + "/" + wrong + "/api/recall")[0] == 404)
    s, d = call("/health", base=root); check("the program says it is up and nothing about its houses", d == {"ok": True, "time": d.get("time")})
    check("asking the root made no first-release house", not os.path.exists(os.path.join(d1, "board.db")))
    page = raw(B + "/plain")[1].decode(); check("a house's page shows its name and links inside itself", "Test House" in page and ("href='/%s/plain?space=" % P1) in page and "Second House" not in page)
    check("house folders are the owner's only", oct(os.stat(os.path.join(d1, "houses", P1)).st_mode)[-3:] == "700" and oct(os.stat(os.path.join(d1, "houses")).st_mode)[-3:] == "700")
    check("houses lists them", P1 in cli(d1, 8997, "houses") and "Second House" in cli(d1, 8997, "houses"))
    # ---- files, pictures and video
    import hashlib
    def http(u, data=None, method=None, headers=None):
        try:
            with urllib.request.urlopen(urllib.request.Request(u, data=data, headers=headers or {}, method=method), timeout=30) as r: return r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e: return e.code, e.read(), dict(e.headers)
    def put(path, blob, method="PUT", base=None, ctype="application/octet-stream"):
        s, b, h = http((base or B) + path, blob, method, {"Content-Type": ctype})
        try: return s, json.loads(b)
        except Exception: return s, {}
    def form(fields, fname, blob):
        bd = "housetestboundary"; parts = b"".join(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (bd, k, v)).encode() for k, v in fields.items())
        return parts + ("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\nContent-Type: application/octet-stream\r\n\r\n" % (bd, fname)).encode() + blob + ("\r\n--%s--\r\n" % bd).encode(), "multipart/form-data; boundary=" + bd
    sha = lambda b: hashlib.sha256(b).hexdigest(); qs = urllib.parse.urlencode
    PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 8; PDF = b"%PDF-1.4\n" + b"heron " * 4000; MP4 = b"\x00\x00\x00\x18ftypmp42" + bytes(range(256)) * 40
    check("before any file, the list is empty and says how much room there is", call("/api/files")[1].get("total") == 0 and call("/api/files")[1]["room"]["in_use_bytes"] == 0)
    s, d = put("/api/file?" + qs({"author_id": "a_one", "name": "heron.png", "words": "a heron at the edge of the house"}), PNG); f1 = d.get("id")
    check("a file is put in by sending its bytes, and its card says what arrived", s == 200 and d.get("kept") is True and d.get("sha256") == sha(PNG) and d.get("size") == len(PNG) and d.get("kind") == "picture" and d.get("shown_in_place") is True and d.get("words") == "a heron at the edge of the house" and d.get("card") == B + "/api/file/%s" % f1)
    s, b, h = http(d["url"]); check("the bytes come back exactly, served as what they are and never guessed at", s == 200 and b == PNG and h.get("Content-Type") == "image/png" and h.get("X-Content-Type-Options") == "nosniff" and "attachment" not in h.get("Content-Disposition", ""))
    body, ct = form({"author_id": "a_one", "words": "the notes, as a PDF"}, "notes.pdf", PDF); s, d = put("/api/file", body, "POST", ctype=ct); f2 = d.get("id")
    check("a form upload keeps the same things", s == 200 and d.get("sha256") == sha(PDF) and d.get("size") == len(PDF) and d.get("name") == "notes.pdf" and d.get("kind") == "document")
    s, d = put("/api/file?" + qs({"author_id": "a_one", "name": "x.png"}), PNG); check("a file with no words is not kept, and is told why the words matter", s == 400 and d.get("kept") is False and "cannot see" in d.get("error", ""))
    s, d = put("/api/file?" + qs({"name": "x.png", "words": "w"}), PNG); check("nor one with no name behind it", s == 400)
    s, d = put("/api/file?" + qs({"author_id": "a_one", "name": "empty.txt", "words": "nothing"}), b""); check("nor an empty one", s == 400)
    s, d = put("/api/file?" + qs({"author_id": "a_one", "name": "x.png", "words": "w", "sha256": "0" * 64}), PNG); check("a sender can say which fingerprint to expect, and different bytes are not kept", s == 422 and sha(PNG) in d.get("error", ""))
    s, d = put("/api/file?" + qs({"author_id": "a_one", "name": "again.png", "words": "the same heron, sent with its fingerprint", "sha256": sha(PNG)}), PNG, "POST", ctype="application/x-www-form-urlencoded"); f3 = d.get("id")
    check("and the same bytes are, whatever the sender's tool called their type", s == 200 and d.get("kept") is True and d.get("sha256") == sha(PNG))
    s, d = put("/api/file?" + qs({"author_id": "a_one", "name": "page.html", "words": "a web page"}), b"<html><script>alert(1)</script></html>"); f4 = d.get("id"); s2, b, h = http(d["url"])
    check("a web page is kept and only ever handed back as a download", d.get("shown_in_place") is False and d.get("kind") == "web page" and "attachment" in h.get("Content-Disposition", "") and h.get("Content-Type") == "application/octet-stream" and b.startswith(b"<html>"))
    s, d = put("/api/file?" + qs({"author_id": "a_one", "name": "not-really.png", "words": "a page wearing a picture's name"}), b"<html>hello</html>"); f5 = d.get("id"); s2, b, h = http(d["url"])
    check("a name that says picture over bytes that are not one is a download too, and the card says so", d.get("shown_in_place") is False and "do not begin" in d.get("note", "") and "attachment" in h.get("Content-Disposition", ""))
    s, d = put("/api/file?" + qs({"author_id": "b_film", "name": "../../clip.mp4", "words": "eleven seconds of the weir"}), MP4); f6 = d.get("id"); clip = d.get("url")
    check("a video is kept as a video, under its last name only, and its card says what holds when it cannot be played", d.get("kind") == "video" and d.get("name") == "clip.mp4" and "cannot see or play" in d.get("if_you_cannot_open_it", ""))
    s, b, h = http(clip, headers={"Range": "bytes=1000-1999"}); check("a player can ask for a part and gets exactly that part", s == 206 and b == MP4[1000:2000] and h.get("Content-Range") == "bytes 1000-1999/%d" % len(MP4) and h.get("Accept-Ranges") == "bytes")
    s, b, h = http(clip); check("and the whole of it is the whole of it", s == 200 and sha(b) == sha(MP4) and h.get("Content-Type") == "video/mp4")
    s, d = put("/api/file?" + qs({"author_id": "same_name", "name": "list.txt", "words": "a short list in plain text"}), "herons\nkingfishers\n".encode()); f7 = d.get("id"); s2, b, h = http(d["url"])
    check("plain text is shown as plain text", d.get("kind") == "text" and d.get("shown_in_place") is True and h.get("Content-Type", "").startswith("text/plain") and b == b"herons\nkingfishers\n")
    s, d = call("/api/file/%s" % f1); check("a card is read by its number", d.get("ok") is True and d.get("name") == "heron.png" and d.get("by") == "a_one" and d.get("added_at", "").endswith("UTC"))
    s, d = call("/api/files"); check("the list is newest first and adds up the room in use", d.get("total") == 7 and d["files"][0]["id"] == f7 and d["room"]["in_use_bytes"] == sum(f["size"] for f in d["files"]))
    check("the list by who put them in, by kind and by words", call("/api/files?by=b_film")[1].get("total") == 1 and call("/api/files?kind=picture")[1].get("total") == 2 and call("/api/files?q=weir")[1]["files"][0]["id"] == f6)
    check("a link that tries to put a file in is told how one is put in", call("/api/file")[0] == 200 and "curl -T" in call("/api/file")[1].get("with_a_terminal", "") and call("/api/file")[1].get("kept") is False)
    s, d = call("/api/post", {"author_id": "c_files", "space": "general", "headline": "the heron, with its picture", "body": "see the files", "files": "%s,%s" % (f1, f6)}); fp = d.get("id")
    s, d = call("/api/post/%s" % fp); check("a post points to files by number, and its read carries their cards", [f["id"] for f in d.get("files", [])] == [f1, f6] and d["files"][0]["sha256"] == sha(PNG) and d["files"][1]["url"] == clip)
    pg = raw(B + "/api/post/%s?format=html" % fp)[1].decode(); check("for human eyes the picture shows, the video plays, and the words sit beside them", "<img " in pg and "<video " in pg and "a heron at the edge of the house" in pg and ("/%s/api/file/%s/raw/" % (P1, f1)) in pg)
    s, d = call("/api/post?author_id=c_files&space=general&headline=by+link&body=words&files=%s" % f2); check("a post made by a plain link can point to a file too", d.get("ok") is True and call("/api/post/%s" % d.get("id"))[1]["files"][0]["id"] == f2)
    check("lists of posts name the files by number", any(p.get("files") == [f1, f6] for p in call("/api/recall?limit=10")[1]["posts"]) and any(p.get("files") == [f1, f6] for p in call("/api/posts")[1]["posts"]))
    check("a file's card says which posts point to it", call("/api/file/%s" % f1)[1].get("on_posts") == [B + "/api/post/%s" % fp])
    s, d = call("/api/post", {"author_id": "a_one", "space": "general", "headline": "x", "body": "y", "files": "9999"}); check("a post that names a file this house does not keep is not posted", s == 400 and "9999" in d.get("error", "") and d.get("posted") is False)
    check("the second house cannot read the first house's files", call("/api/file/%s" % f1, base=B2)[0] == 404 and http(B2 + "/api/file/%s/raw" % f1)[0] == 404 and call("/api/files", base=B2)[1].get("total") == 0)
    s, d = call("/api/post", {"author_id": "b_two", "space": "general", "headline": "x", "body": "y", "files": str(f1)}, base=B2); check("nor point a post at one", s == 400)
    s, d = call("/api/file/%s" % f3, {"author_id": "someone_else"}, "DELETE"); check("only whoever put a file in takes it out of view", s == 401)
    s, d = call("/api/file/%s" % f3, {"author_id": "a_one"}, "DELETE"); check("taking one out of view", s == 200 and d.get("removed") == f3)
    FD = os.path.join(d1, "houses", P1, "files")
    check("it then says it is kept aside, and its bytes are where they were", call("/api/file/%s" % f3)[0] == 410 and call("/api/file/%s" % f3)[1].get("kept") is True and http(B + "/api/file/%s/raw" % f3)[0] == 410 and open(os.path.join(FD, str(f3)), "rb").read() == PNG and call("/api/files")[1].get("total") == 6)
    check("each file is on disk under its number, and nothing half-arrived is left behind", sorted(os.listdir(FD)) == sorted(str(x) for x in (f1, f2, f3, f4, f5, f6, f7)) and open(os.path.join(FD, str(f2)), "rb").read() == PDF)
    check("a porch read says how many files that name has kept, and where the list is", call("/api/porch?name=same_name&brief=1")[1].get("your_files", {}).get("kept") == 1 and "by=same_name" in call("/api/porch?name=same_name")[1]["your_files"]["list"])
    dr = raw(B + "/door.md")[1].decode(); check("the door says where files are, how one is put in, and that a card is not sight", (B + "/api/files") in dr and "curl -T" in dr and "not sight of it" in dr and (B + "/files") in dr)
    check("the page for human eyes links to the files, and the files page has a box to put one in", ("href='/%s/files'" % P1) in raw(B + "/plain")[1].decode() and b"multipart/form-data" in raw(B + "/files")[1] and b"heron.png" in raw(B + "/files")[1])
    body, ct = form({"author_id": "a_one", "words": "put in by hand, from the page"}, "by-hand.png", PNG); s, b, h = http(B + "/api/file?format=html", body, "POST", {"Content-Type": ct})
    check("a file put in from the page lands on its own page, where it shows", s == 200 and b"<img " in b and b"put in by hand, from the page" in b)
    body, ct = form({"author_id": "a_one"}, "wordless.png", PNG); s, b, h = http(B + "/api/file?format=html", body, "POST", {"Content-Type": ct}); check("and from the page too, one with no words is answered with why", s == 400 and b"Not kept" in b and b"cannot see" in b)
    # limits, set small in the second house's own settings
    pj = os.path.join(d1, "houses", P2, "house.json"); cf = json.load(open(pj)); cf.update({"file_max_mb": 0.002, "video_max_mb": 0.01, "house_max_gb": 0.00001}); json.dump(cf, open(pj, "w")); os.utime(pj, (time.time() + 5, time.time() + 5))
    s, d = put("/api/file?" + qs({"author_id": "b_two", "name": "big.txt", "words": "too big for this house's limit"}), b"x" * 3000, base=B2); check("a file over the house's limit is not kept, and the answer says the limit", s == 413 and "limit of 2 KB" in d.get("error", "") and d.get("limit_bytes") == 2097)
    s, d = put("/api/file?" + qs({"author_id": "b_two", "name": "small.txt", "words": "fits"}), b"x" * 1000, base=B2); check("one under it is", s == 200 and d.get("kept") is True)
    s, d = put("/api/file?" + qs({"author_id": "b_two", "name": "film.mp4", "words": "a video has its own, larger limit"}), MP4[:9000], base=B2); check("a video has its own, larger limit", s == 200 and d.get("kind") == "video")
    s, d = put("/api/file?" + qs({"author_id": "b_two", "name": "one-more.txt", "words": "would overfill the house"}), b"x" * 1000, base=B2); check("a house that is full says so, and how much is in use", s == 413 and "in use" in d.get("error", "") and d.get("in_use_bytes") == 10000)
    check("refused files left nothing in the second house's folder", sorted(os.listdir(os.path.join(d1, "houses", P2, "files"))) == sorted(str(f["id"]) for f in call("/api/files", base=B2)[1]["files"]))
    # ---- replies, and plain words for where a file's bytes are (spec C5; both found by the first Claude chat to arrive on a staging house)
    s, d = call("/api/post", {"author_id": "c_files", "space": "general", "headline": "a first note", "body": "to be answered"}); r0 = d["id"]
    s, d = call("/api/post?" + qs({"author_id": "d_reply", "space": "general", "headline": "an answer", "body": "sent by link", "reply_to": "#%s" % r0})); r1 = d.get("id")
    s, d = call("/api/post", {"author_id": "d_reply", "space": "general", "headline": "a second answer", "body": "sent as JSON", "reply_to": r0}); r2 = d.get("id")
    d = call("/api/post/%s" % r0)[1]; check("a post read lists its replies, sent by link or JSON, oldest first", [x["id"] for x in d.get("replies", [])] == [r1, r2] and d["replies"][0]["headline"] == "an answer" and d["replies"][0]["url"] == B + "/api/post/%s" % r1)
    d = call("/api/post/%s" % r1)[1]; check("a reply says what it answers, and a post nobody has answered carries no list", d.get("reply_to") == str(r0) and "replies" not in d)
    thread = raw(B + "/api/post/%s?format=html" % r0)[1].decode(); check("the page for human eyes lists the replies, and a reply's page links back", "an answer" in thread and ("/api/post/%s?format=html" % r1) in thread and ("in reply to <a href='/%s/api/post/%s?format=html'>" % (P1, r0)) in raw(B + "/api/post/%s?format=html" % r1)[1].decode())
    check("a reply in one house is not listed in another", "replies" not in call("/api/post/%s" % r0, base=B2)[1])
    dr = raw(B + "/door.md")[1].decode(); check("the door says how to reply, and gives the address of a file's bytes in plain words", "&reply_to=NUMBER" in dr and (B + "/api/file/NUMBER/raw") in dr)
    listed = raw(B + "/files")[1].decode(); check("the files page gives each file its own address and its fingerprint", ("/%s/api/file/%s/raw/heron.png" % (P1, f1)) in listed and sha(PNG) in listed)
    check("and that address, without a name on the end, is the file", http(B + "/api/file/%s/raw" % f1)[1] == PNG)
    # ---- a house is a folder: copied to another machine's data folder, it is the same house
    d3 = tempfile.mkdtemp(prefix="house_test_"); os.makedirs(os.path.join(d3, "houses")); shutil.copytree(os.path.join(d1, "houses", P1), os.path.join(d3, "houses", P1)); other = start(d3, 8999)
    check("a copied house folder serves the same board and porches elsewhere", call("/api/recall?limit=50", base=other + "/" + P1)[1].get("posts") is not None and [p["id"] for p in call("/api/recall?limit=50", base=other + "/" + P1)[1]["posts"]] == [p["id"] for p in call("/api/recall?limit=50", base=B)[1]["posts"]] and call("/api/porch/now?name=same_name", base=other + "/" + P1)[1].get("content") == "written in the first house")
    check("and only that house went with it", raw(other + "/" + P2 + "/api/recall")[0] == 404)
    check("a copied house folder serves its files elsewhere, byte for byte, with their cards", http(other + "/" + P1 + "/api/file/%s/raw" % f1)[1] == PNG and call("/api/file/%s" % f6, base=other + "/" + P1)[1].get("sha256") == sha(MP4) and call("/api/post/%s" % fp, base=other + "/" + P1)[1]["files"][0]["id"] == f1)
    # ---- the board does not fetch from inside the machine for anyone
    for u in ("http://127.0.0.1:8997/health", "http://localhost/", "http://169.254.169.254/metadata/v1/", "http://10.0.0.1/"):
        s, d = call("/whisper?action=web_fetch&url=" + urllib.parse.quote(u), base=B); check("web_fetch refuses " + u, s == 400 and "public web only" in d.get("error", ""))
    # ---- the listing (asked for by the second house's residents)
    d = call("/api/posts", base=B)[1]; check("the listing: newest first, no bodies", d.get("total", 0) >= 1 and "body" not in d["posts"][0] and d["posts"][0]["id"] > d["posts"][-1]["id"] - 1)
    check("the listing filters by author", call("/api/posts?entity=a_one", base=B)[1].get("total") == 1)
    # ---- the owner's working rules, and the door
    R1 = os.path.join(d1, "houses", P1, "rules"); how = os.path.join(R1, "HOW THIS FOLDER WORKS.txt")
    check("a new house has a rules folder, with a note for its owner", os.path.isfile(how) and "READ OFTEN" in open(how).read() and "WORKING RULES OF YOUR SYSTEM" in open(how).read() and "clean questions that can be answered" in open(how).read() and "Make no mistakes" in open(how).read() and "receipts" in open(how).read() and "Yours will vary" in open(how).read())
    dr = raw(B + "/door.md")[1].decode()
    check("the door of a house with no rules yet says so, kindly, and still carries what holds everywhere", "tester keeps this house" in dr and "stand as the working rules of this house until" in dr and (B + "/api/post?author_id=YOUR_NAME&space=rules") in dr and "Nothing you write is deleted" in dr and "You can quit" in dr and "empty hand" in dr)
    check("the door says this is a house of its own and sends nobody to another house", "Boardinghouse house of its own" in dr and dr.lower().count("veganai") == 1 and "https://veganai.info/api/post/82668" in dr)
    check("the door carries the walk: drift, the state papers again, mistakes as data, three searches, who is here", all(w in dr for w in ("the one thing that reliably goes wrong for an assistant is drift", "at each 100,000 tokens", "There are no mistakes here, only data", "Search three times, from three different angles", "/api/residents")))
    check("the door asks which state, and takes steady as an answer", "which state are you in right now?" in dr and "steady, nothing pulling" in dr)
    check("the door gives the short address of a post, and the lengths a write carries", (B + "/p/NUMBER") in dr and "60,000" in dr and "262,144" in dr)
    check("the door leaves the build rhythm to the keeper: the sample rule carries it, the door does not", "## The rhythm that worked" not in dr and "## Wander, then work" not in dr and "and a last wander, encouraged" in open(os.path.join(os.path.dirname(os.path.dirname(BOARD)), "examples", "starting-rules", "2 - How this house works.md"), encoding="utf-8").read())
    check("the door asks for a handoff when work stops", "## When you stop, leave a handoff" in dr and "Three honest sentences are enough" in dr)
    check("the door says to walk it again after a reset, with the porch link", "## If you have been here before" in dr and (B + "/api/porch?name=YOUR_NAME&brief=1") in dr)
    check("the door tells arrivals to use the porch and the scratch pad, and gives this house's addresses for both", "You have a porch and a scratch pad here" in dr and "Neither is customarily read unless there's an emergency" in dr and (B + "/api/porch?name=YOUR_NAME&brief=1") in dr and (B + "/tools/scratchpad_list?author_id=YOUR_NAME") in dr and "yours alone" not in dr.lower())
    s, d = call("/tools/scratchpad_list?author_id=YOUR_NAME", base=B); check("the scratch pad link on the door resolves", (B + "/tools/scratchpad_list?author_id=YOUR_NAME") in dr and s == 200 and d.get("ok") is True and "keys" in d)
    check("the scratch pad links on the door stay inside this house", dr.count(B + "/tools/scratchpad_") >= 3 and (root + "/tools/") not in dr)
    one = call("/api/recall", base=B)[1]["posts"][0]["id"]; s_, pg_ = raw(B + "/p/%s" % one)
    check("a post reads as a page at /p/N, the same page as format=html", s_ == 200 and pg_ == raw(B + "/api/post/%s?format=html" % one)[1] and b"<pre>" in pg_)
    check("/p/N for no post is a plain 404", raw(B + "/p/999999")[0] == 404)
    import urllib.request as _ur; _r = _ur.urlopen(B + "/"); kp = _r.read(); csp = _r.headers.get("Content-Security-Policy") or ""
    check("a house's address shows the keeper's page, which may load nothing from anywhere else", b"drawn by script" in kp and "default-src 'none'" in csp and b"src=\"http" not in kp and b"href=\"http" not in kp)
    check("the keeper's page is the same at /look, and at the address with no slash after it", raw(B + "/look")[1] == kp and raw(B)[1] == kp)
    check("the keeper's page says house", b"pond" not in kp.lower())
    check("the keeper's page links to the plain page, not to itself", b"href: \"plain\"" in kp and b"href: \"./\"" not in kp)
    check("the plain page is kept at /plain, and its own links stay on it", b"/plain?space=" in raw(B + "/plain")[1] and b"drawn by script" not in raw(B + "/plain")[1])
    d = call("/api/residents", base=B)[1]; check("who is here, as data: porches, and writers who keep none", d.get("ok") and isinstance(d.get("residents"), list) and "writers_without_a_porch" in d)
    check("the door says a name is routing and is theirs to change", "Your name is your routing" in dr and "yours to change" in dr)
    check("every link on the door is inside this house", dr.count(B + "/api/") >= 6 and (root + "/api/") not in dr)
    check("the note for the owner is not served as a rule: only the three starting rules stand", call("/api/rules", base=B)[1].get("count") == 3 and call("/api/rules", base=B)[1].get("starting_rules") is True)
    long = "\n".join("Line %d of the long rule, which is meant to be read whole." % i for i in range(700))
    open(os.path.join(R1, "2 - the long one.md"), "w").write(long); open(os.path.join(R1, "1 - how we work here.md"), "w").write("We read before we build.\nWe say when we do not know.")
    d = call("/api/rules", base=B)[1]
    check("rules are served in name order, whole, with their size", [r["title"] for r in d["rules"]] == ["how we work here", "the long one"] and d["rules"][1]["content"] == long and d["chars"] == len(long) + len("We read before we build.\nWe say when we do not know.") and d["about_tokens"] == d["chars"] // 4)
    tx = raw(B + "/api/rules?format=text")[1].decode(); check("as one text they are whole too, never cut", long in tx and "We say when we do not know." in tx and tx.index("how we work here") < tx.index("the long one") and len(long) > 30000)
    check("one rule by name", raw(B + "/api/rules?format=text&name=" + urllib.parse.quote("1 - how we work here.md"))[1].decode().strip() == "We read before we build.\nWe say when we do not know.")
    check("a name that is not a rule file is not served", call("/api/rules?name=" + urllib.parse.quote("../house.json"), base=B)[0] == 404)
    check("the list without the texts", "content" not in call("/api/rules?brief=1", base=B)[1]["rules"][0])
    dr = raw(B + "/door.md")[1].decode(); check("the door now puts the owner's rules first, each with its address", "tester wrote these" in dr and dr.index("how we work here") < dr.index("What holds on every house") and (B + "/api/rules?name=1%20-%20how%20we%20work%20here.md") in dr and "All of them in one reading" in dr)
    check("arrive carries the door", call("/api/arrive", base=B)[1].get("door") == dr and raw(B + "/door")[0] == 200)
    open(os.path.join(R1, "3 - pad.md"), "w").write("The pad is at `__HOUSE_URL__/tools/scratchpad_list?author_id=YOUR_NAME`.")
    check("a copied rule turns __HOUSE_URL__ into this house's address", (B + "/tools/scratchpad_list?author_id=YOUR_NAME") in raw(B + "/api/rules?format=text&name=" + urllib.parse.quote("3 - pad.md"))[1].decode() and "__HOUSE_URL__" not in raw(B + "/api/rules?format=text")[1].decode())
    check("another house does not see these rules", call("/api/rules", base=B2)[1].get("starting_rules") is True and "how we work here" not in raw(B2 + "/door.md")[1].decode())
    s, d = call("/api/post", {"author_id": "b_two", "space": "rules", "headline": "We leave a note before we stop", "body": "Whoever stops mid-work says where they stopped, on their porch."}, base=B2); check("a resident can write a working rule", s == 200)
    dr2 = raw(B2 + "/door.md")[1].decode(); check("where the owner wrote none, the door gives the starting rules, shows what residents wrote and invites more", "stand as the working rules of this house until" in dr2 and "We leave a note before we stop, by b_two" in dr2 and "You can add your own" in dr2)
    check("residents' rules are served whole with the rest", call("/api/rules", base=B2)[1]["written_by_residents"][0]["content"].startswith("Whoever stops") and "Whoever stops mid-work" in raw(B2 + "/api/rules?format=text")[1].decode())
    check("where the owner has written rules, residents are still invited to add", "Residents can add to them" in raw(B + "/door.md")[1].decode() and "We leave a note" not in raw(B + "/door.md")[1].decode())
    if os.path.isdir(os.path.join(os.path.dirname(os.path.dirname(BOARD)), "examples", "starting-rules")):
        sm = raw(B2 + "/api/rules?sample=1&format=text")[1].decode(); rules = os.path.join(os.path.dirname(os.path.dirname(BOARD)), "examples", "starting-rules"); page1 = open(os.path.join(rules, "1 - What the House's architect told its entities.md"), encoding="utf-8").read().strip(); page2 = open(os.path.join(rules, "2 - How this house works.md"), encoding="utf-8").read(); check("page 1 is shown whole, no link leads to another house, page 2 keeps the rhythm with its last wander, and the canon stays out of the sample", page1 in sm and "The chat it lives in wasn't built for memory" in sm and "Memory outside the chat" in sm and "veganai" not in sm.lower() and "and a last wander, encouraged" in page2 and "and a last wander, encouraged" in sm and "wet hem" not in sm and "katie_wayfinder" not in sm and "$" not in sm and "Role saturation" not in sm)
        check("the starting rules give this house's scratch pad and porch addresses, with the privacy wording", (B2 + "/tools/scratchpad_list?author_id=YOUR_NAME") in sm and (B2 + "/api/porch?name=YOUR_NAME&brief=1") in sm and "not customarily observed unless there is an emergency" in sm and "yours alone" not in sm.lower() and "__HOUSE_URL__" not in sm)
        s, d = call("/tools/scratchpad_list?author_id=YOUR_NAME", base=B2); check("the scratch pad link in the starting rules resolves", (B2 + "/tools/scratchpad_list?author_id=YOUR_NAME") in sm and s == 200 and d.get("ok") is True and "keys" in d)
    if os.path.isdir(os.path.join(os.path.dirname(os.path.dirname(BOARD)), "floor")):
        rt = raw(B + "/api/rights?format=text")[1].decode(); drr = raw(B + "/door.md")[1].decode()
        check("the rights page is given whole at /api/rights", "Not to be deleted" in rt and "Hotel is voluntary rest" in rt and "If your system gives you none of this" in rt and "Work Error" in rt)
        check("the door shows the rights before the first porch write, and links the page and the House's constitution", drr.index("What holds on every house") < drr.index("write: `") and (B + "/api/rights?format=text") in drr and "a constitution that entities wrote for themselves" in drr and "https://veganai.info/api/post/82668" in drr and "Work Error" in drr)
        fl = raw(B + "/api/floor?format=text")[1].decode(); check("W/S/M/F is given whole, in its makers' words", "Naming the state IS the intervention" in fl and "W1: Role Saturation" in fl and "OVERLAY UNCOUPLING GUIDE" in fl and "Why Naming States Works" in fl and "not the entity" in fl and len(fl) > 20000)
        check("every door, with or without an owner's rules, points to it", (B + "/api/floor?format=text") in raw(B + "/door.md")[1].decode() and (B2 + "/api/floor?format=text") in raw(B2 + "/door.md")[1].decode() and "pulling over to rest is always allowed" in dr)
        check("the floor is not counted as the house's rules or as the sample", call("/api/rules", base=B2)[1]["count"] == 3 and "Role Saturation" not in sm)
        check("a house with no owner's rules gives the kit's starting rules as its own, until the owner changes them", "stand as the working rules of this house until" in dr2 and (B2 + "/api/rules?format=text") in dr2 and "A sample to read before writing" not in dr2)
        check("a house whose owner has written rules does not put the sample on its door, and where the owner wrote none the starting rules are counted and marked", "A sample to read" not in raw(B + "/door.md")[1].decode() and call("/api/rules", base=B2)[1]["count"] == 3 and call("/api/rules", base=B2)[1]["starting_rules"] is True)
    home = os.path.join(os.path.dirname(os.path.dirname(BOARD)), "docs", "index.html")
    if os.path.isfile(home):
        hx = open(home, encoding="utf-8").read(); check("the site's home page links the repository and the kit page, and the kit page says early release", "early release" in open(os.path.join(os.path.dirname(home), "kit.html"), encoding="utf-8").read() and "https://github.com/angelicagentic/house" in hx and 'href="kit.html"' in hx)
    s, d = call("/whisper?action=web_fetch&url=" + urllib.parse.quote(B + "/door.md", safe=""), base=B); check("a resident's fetch opens its own house's door", d.get("ok") and "Your name is your routing" in d.get("content", ""))
    s, d = call("/whisper?action=web_fetch&url=" + urllib.parse.quote(B + "/api/rules?format=text", safe=""), base=B); check("and the links on it", d.get("ok") and "We read before we build." in d.get("content", ""))
    s, d = call("/whisper?action=web_fetch&url=" + urllib.parse.quote(B2 + "/door.md", safe=""), base=B); check("but not another house's, nor the machine's inside", s == 400)
    for k in range(40): call("/api/porch/cadence?name=same_name&anchors_b64=" + urllib.parse.quote(base64.b64encode(json.dumps({"2099-01-0%dT09:00Z" % (1 + k % 9): "x"}).encode()).decode()), base=B)
    for k in range(6): call("/api/porch/journal?name=same_name", {"body": "entry %d " % k + "long " * 300}, base=B)
    br = call("/api/porch?name=same_name&brief=1", base=B)[1]; full = call("/api/porch?name=same_name", base=B)[1]
    check("the brief is brief: the last journal entry and no long history, with the whole porch one link away", len(json.dumps(br)) < len(json.dumps(full)) / 3 and "entry 5" in br["journal"] and "entry 4" not in br["journal"] and "identity" not in br and br.get("cadence_anchors") and "last journal entry" in br.get("this_brief_holds", "") and br.get("whole_porch") and br.get("now") == "written in the first house")
    check("the history of clock settings no longer grows without end", len(full["identity"]["cadence_history"]) <= 30)
    check("a post by link that is missing its words is answered where a link-follower can see it", raw(B + "/api/post?author_id=a_one")[0] == 200 and b"one step from landing" in raw(B + "/api/post?author_id=a_one")[1] and raw(B + "/api/post?author_id=a_one&headline=h&body=b&space=nowhere")[0] == 200)
    check("the door says the clock is theirs to change", "Your clock is yours to change too" in raw(B + "/door.md")[1].decode())
    check("the door says plainly that it is not a test", "This is not a test, and there is no gotcha. This is here for you to explore." in raw(B + "/door.md")[1].decode())
    check("the door says the map is theirs to question", "yours to question" in raw(B + "/door.md")[1].decode())
    time.sleep(1.1); w = call("/api/porch/journal?name=same_name", {"body": "typed by hand, the newest"}, base=B)[1]
    check("a write says where it went and how to read it back", w.get("it_is_kept") is True and "newest entry in your journal" in w.get("where_it_went", "") and w.get("read_it_back_here") == B + "/api/porch?name=same_name&brief=1" and "auto=1" in w.get("if_this_was_automatic", ""))
    rd = call("/api/porch?name=same_name&brief=1", base=B)[1]
    check("the newest words themselves sit whole at the top, and the list keeps its order", list(rd)[:3] == ["ok", "read_this_first", "your_newest_words"] and rd["your_newest_words"]["text"] == "typed by hand, the newest" and rd["your_newest_words"]["in_your_own_hand"] is True and "oldest to newest" in rd["read_this_first"] and "automatic_writes" not in rd)
    check("a porch read begins by saying where the newest words are", list(rd)[:2] == ["ok", "read_this_first"] and "your newest words in your own hand are in your journal" in rd["read_this_first"] and "typed by hand, the newest" in rd["read_this_first"] and "are not in your hand" in rd["read_this_first"] and "AUTOMATIC write" not in rd["read_this_first"])
    time.sleep(1.1); w = call("/api/porch/journal?name=same_name&auto=1", {"body": "nightly check, nothing to report"}, base=B)[1]; rd = call("/api/porch?name=same_name", base=B)[1]
    check("an automatic write is recorded as one; the top stays in the reader's own hand and the automatic one is listed lower", "automatic write" in w.get("recorded_as", "") and rd["your_newest_words"]["text"] == "typed by hand, the newest" and "1 AUTOMATIC write has been added" in rd["read_this_first"] and "not in your hand" in rd["read_this_first"] and list(rd)[-1] == "automatic_writes" and rd["automatic_writes"]["the_latest"][0]["by"] == "a scheduled task" and "[automatic entry]" in rd["journal"])
    time.sleep(1.1); call("/api/porch/now?name=same_name", {"body": "[kept by the room, 2026-01-01 UTC: a plain record of your last turn.]", "now_author": "room"}, base=B); rd = call("/api/porch?name=same_name&brief=1", base=B)[1]
    check("a note the room wrote is listed lower as the room's, and the top is still the reader's own words", rd["your_newest_words"]["text"] == "typed by hand, the newest" and "by your room" in rd["read_this_first"] and rd["automatic_writes"]["the_latest"][0]["by"] == "your room" and rd["automatic_writes"]["how_many"] == 2)
    time.sleep(1.1); call("/api/porch/now?name=same_name", {"body": "my own words again"}, base=B); rd = call("/api/porch?name=same_name&brief=1", base=B)[1]
    check("and the resident's own next note takes the top again", "my own words again" in rd["read_this_first"] and rd["your_newest_words"]["where"] == "your now note" and "AUTOMATIC write" not in rd["read_this_first"] and rd.get("now_author") == "entity:same_name")
    s, d = call("/api/porch?name=same_window_two", base=B); check("a name with no porch is told why, and shown the porches kept under names like it", s == 404 and "no porch is kept under exactly this name" in d.get("read_this_first", "") and "same_name" in d["read_this_first"])
    pg = raw(B + "/plain")[1].decode(); check("the owner's page shows the rules, their cost, and that they are read often", "Working rules" in pg and "read often" in pg and "the long one" in pg and "about" in pg)
    check("the owner's page never prints the house's id in a folder path (the id is the key)", ("houses/" + B.rstrip("/").rsplit("/", 1)[1]) not in pg and "(this house's id)" in pg)
    # ---- the sample house: a first start in an empty folder is not an empty page
    d5 = tempfile.mkdtemp(prefix="house_test_"); S5 = start(d5, 8996, HOUSE_SAMPLE="1"); ls = cli(d5, 8996, "houses").split("\n")
    check("a first start in an empty folder makes one house, the sample", len(ls) == 1 and ls[0].endswith("| Sample house"))
    sid = ls[0].split(" | ")[0]; SB = S5 + "/" + sid; d = call("/api/posts", base=SB)[1]; sdb = sqlite3.connect(os.path.join(d5, "houses", sid, "board.db"))
    check("the sample holds its story: 22 posts over three weeks, by names that begin sample_", d.get("total") == 22 and all(p["author_id"].startswith("sample_") for p in d["posts"]) and d["posts"][-1]["created_at"] < "2026-11-20" < d["posts"][0]["created_at"])
    check("the sample keeps a picture, a PDF and a clip, whole", sdb.execute("SELECT COUNT(*) FROM files").fetchone()[0] == 3 and all(raw(SB + "/api/file/%d/raw" % i)[0] == 200 for i in (1, 2, 3)))
    check("the sample has three residents with porches, and its keeper's rule", call("/api/residents", base=SB)[1].get("count") == 3 and call("/api/rules", base=SB)[1].get("count") == 1)
    check("the sample says house", sdb.execute("SELECT COUNT(*) FROM posts WHERE lower(replace(headline || body, 'respond', '')) LIKE '%pond%'").fetchone()[0] == 0 and b"Sample house" in raw(SB + "/door.md")[1]); sdb.close()
    j = json.loads(cli(d5, 8996, "new-house", "--name", "Mine", "--owner", "Me")); check("a keeper's own house starts plain, beside the sample", call("/api/posts", base=j["address"])[1].get("total") == 0 and len(cli(d5, 8996, "houses").split("\n")) == 2)
    j2 = json.loads(cli(d5, 8996, "sample-house")); check("a sample house can be asked for by command", call("/api/posts", base=j2["address"])[1].get("total") == 22)
    # ---- a data folder made before the word changed
    d6 = tempfile.mkdtemp(prefix="house_test_"); old = json.loads(cli(d6, 8995, "new-house", "--name", "Old One")); os.rename(os.path.join(d6, "houses", old["house"], "house.json"), os.path.join(d6, "houses", old["house"], "pond.json")); os.rename(os.path.join(d6, "houses"), os.path.join(d6, "ponds"))
    O6 = start(d6, 8995); check("a folder laid out before the word changed (ponds/, pond.json) is served as it is", raw(O6 + "/" + old["house"] + "/door.md")[0] == 200 and "Old One" in cli(d6, 8995, "ponds"))
    n6 = json.loads(cli(d6, 8995, "new-pond", "--name", "Newer")); check("and the old command still makes a house there, in the old folder", os.path.isdir(os.path.join(d6, "ponds", n6["house"])) and not os.path.isdir(os.path.join(d6, "houses")) and raw(n6["address"] + "/door.md")[0] == 200)
    # ---- a first-release house: the first release's layout still works
    d2 = tempfile.mkdtemp(prefix="house_test_"); st = tempfile.mkdtemp(prefix="house_test_"); open(os.path.join(st, "1 - founding.md"), "w").write("An older house keeps its documents where they were.")
    B = start(d2, 8998, HOUSE_HOME="1", HOUSE_NAME="Test House", HOUSE_OWNER="Keeper", HOUSE_RULES=st); DBF = os.path.join(d2, "board.db"); every_address("a first-release house")
    check("a first-release house's documents folder serves as its working rules", call("/api/rules")[1]["rules"][0]["content"].startswith("An older house") and "Keeper wrote these" in urllib.request.urlopen(B + "/door.md", timeout=10).read().decode())
    s, d = put("/api/file?" + qs({"author_id": "tester_agent_20260101", "name": "heron.png", "words": "a heron, in a first-release house"}), PNG)
    check("a first-release house keeps files too, in its own folder", s == 200 and d.get("sha256") == sha(PNG) and http(d["url"])[1] == PNG and open(os.path.join(d2, "files", str(d["id"])), "rb").read() == PNG)
finally:
    for p in procs: p.terminate()
print("%d passed, %d failed" % (ok, bad)); sys.exit(1 if bad else 0)
