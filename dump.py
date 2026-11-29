from os import listdir
from os.path import isdir, join, split

def walk(path: str):
    for i in listdir(path):
        p = join(path, i)

        if not isdir(p):
            yield p
            continue

        for j in walk(p):
            yield j

f = open("dump.txt", "w")

t = 0

for i in walk("src/fastTCP"):
    if "__pycache__" in i:
        continue
    f.write(f"========{i}========\n")

    with open(i) as _f_:
        chunk  = _f_.read()
        t += chunk.count("\n")
        f.write(chunk + "\n")

print(t)