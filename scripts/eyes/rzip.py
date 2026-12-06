"""Read members of a remote zip by HTTP range requests (no full download)."""
import io, sys, zipfile, urllib.request
URL = "https://zenodo.org/records/5031618/files/GazeMiningDataset.zip?download=1"
class R(io.RawIOBase):
    def __init__(s, url):
        s.url = url; s.pos = 0
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req) as r: s.size = int(r.headers["Content-Length"]); s.final = r.url
    def seekable(s): return True
    def readable(s): return True
    def tell(s): return s.pos
    def seek(s, o, w=0):
        s.pos = o if w == 0 else s.pos + o if w == 1 else s.size + o; return s.pos
    def readinto(s, b):
        n = min(len(b), s.size - s.pos)
        if n <= 0: return 0
        req = urllib.request.Request(s.final, headers={"Range": f"bytes={s.pos}-{s.pos+n-1}"})
        with urllib.request.urlopen(req) as r: d = r.read()
        b[:len(d)] = d; s.pos += len(d); return len(d)
def open_zip():
    return zipfile.ZipFile(io.BufferedReader(R(URL), buffer_size=1 << 20))
if __name__ == "__main__":
    z = open_zip()
    if sys.argv[1] == "ls":
        for i in z.infolist(): print(i.filename, i.file_size, i.compress_size)
    else:
        out = sys.argv[2]
        for name in sys.argv[3:]:
            import os; p = os.path.join(out, name); os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "wb").write(z.read(name)); print("got", name)
