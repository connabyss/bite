"""The robot room's live office: one small pixel picture of every robot crew, redrawn by the Robot manager.

Each crew is a hermit crab at a desk (Tube's family, Black Sun colors). Busy = typing at a mint screen, asleep =
dark screen and a Z, late = amber screen and sweat, broke something = red screen, crab ducked behind the desk.
The manager stands up front with a clipboard; anyone waiting on a reply from us stands in the doorway.
Plain code, no dependencies: it writes the PNG itself, so the Action needs nothing installed.
"""
import struct
import zlib

W, H = 224, 112
BG, BG2, GRID = (8, 22, 16), (12, 44, 31), (22, 66, 48)
FLOOR, FLOOR2 = (18, 30, 24), (24, 40, 32)
OUT = (6, 10, 8)
CASE, CASE2, CASE3 = (216, 206, 178), (170, 158, 128), (236, 230, 210)
DESK, DESK2 = (92, 70, 52), (64, 48, 36)
SCR, MINT, AMBER, RED = (10, 30, 22), (126, 230, 182), (236, 178, 74), (240, 72, 92)
CRAB, CRAB2, CRAB3, LEG = (132, 64, 146), (88, 40, 100), (180, 112, 192), (104, 46, 116)
EYE, WHITE, DIM, SWEAT = (22, 14, 26), (255, 255, 255), (127, 174, 152), (150, 210, 255)
VISIT, VISIT2 = (120, 150, 170), (80, 104, 122)
INK = (196, 214, 205)

STATES = ("busy", "asleep", "late", "broke")
COLS = (4, 46, 88, 130)      # desk x, two rows of four
ROWS = (38, 72)

# 3x5 capitals, enough for the crew names
FONT = {
    "A": "010101111101101", "B": "110101110101110", "C": "011100100100011", "D": "110101101101110",
    "E": "111100110100111", "F": "111100110100100", "G": "011100101101011", "H": "101101111101101",
    "I": "111010010010111", "K": "101101110101101", "L": "100100100100111", "M": "101111111101101",
    "N": "110101101101101", "O": "010101101101010", "P": "110101110100100", "R": "110101110101101",
    "S": "011100010001110", "T": "111010010010010", "U": "101101101101111", "V": "101101101101010",
    "W": "101101111111101", "Y": "101101010010010", " ": "000000000000000", "+": "000010111010000",
    "0": "111101101101111", "1": "010110010010111", "2": "110001010100111", "3": "110001010001110",
    "4": "101101111001001", "5": "111100110001110", "6": "011100111101111", "7": "111001010010010",
    "8": "111101111101111", "9": "111101111001110",
}


class Pic:
    def __init__(self, w=W, h=H):
        self.w, self.h = w, h
        self.px = [[BG] * w for _ in range(h)]

    def set(self, x, y, c):
        if 0 <= x < self.w and 0 <= y < self.h:
            self.px[y][x] = c

    def rect(self, x0, y0, x1, y1, c):
        for y in range(max(0, y0), min(self.h - 1, y1) + 1):
            for x in range(max(0, x0), min(self.w - 1, x1) + 1):
                self.px[y][x] = c

    def text(self, x, y, s, c=INK):
        for ch in s.upper():
            bits = FONT.get(ch, FONT[" "])
            for i, b in enumerate(bits):
                if b == "1":
                    self.set(x + i % 3, y + i // 3, c)
            x += 4

    def sprite(self, x0, y0, rows, pal):
        for yy, row in enumerate(rows):
            for xx, ch in enumerate(row):
                if ch != ".":
                    self.set(x0 + xx, y0 + yy, pal[ch])

    def png(self, scale=5):
        raw = b"".join(b"\x00" + b"".join(bytes(self.px[y][x]) * scale for x in range(self.w)) * 1
                       for y in range(self.h) for _ in range(scale))

        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
        head = struct.pack(">IIBBBBB", self.w * scale, self.h * scale, 8, 2, 0, 0, 0)
        return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def text_width(s):
    return len(s) * 4 - 1


PAL = {"o": OUT, "p": CRAB, "P": CRAB2, "q": CRAB3, "r": LEG, "k": EYE, "w": WHITE, "c": CASE, "C": CASE2}
CRAB_UP = [  # claws up, typing
    "oo............oo",
    "qqo..o....o..oqq",
    "qqqo.ow..ow.oqqq",
    "oqqo.ok..ok.oqqo",
    ".oqooppppppooqo.",
    "..oqppqqqqppqo..",
    "...oppppppppo...",
    "..oPpppppppppPo.",
    "..oPPPPPPPPPPPo.",
]
CRAB_SLEEP = [
    "................",
    "................",
    "................",
    "....o......o....",
    "...okko..okko...",
    "..oooppppppooo..",
    ".oqqppqqqqppqqo.",
    ".oqopppppppopqo.",
    "..oPPPPPPPPPPo..",
]
CRAB_HIDE = [  # only the eyes over the desk edge
    ".....oo..oo.....",
    "....owko.owko...",
    "....okko.okko...",
]
Z = ["11111", "00010", "00100", "01000", "11111"]


def desk(p, x, y, name, state):
    """One crew: crab behind a desk with a monitor; the name under it."""
    # crab first, the desk covers its lower half
    if state == "broke":
        p.sprite(x + 12, y + 6, CRAB_HIDE, PAL)
        p.sprite(x + 10, y + 8, ["oqo", "qqo"], PAL)  # a claw tip on the desk edge
    elif state == "asleep":
        p.sprite(x + 12, y - 1, CRAB_SLEEP, PAL)
        for yy, row in enumerate(Z):  # a Z floating up
            for xx, b in enumerate(row):
                if b == "1":
                    p.set(x + 27 + xx, y + 1 + yy, DIM)
    else:
        p.sprite(x + 12, y - 1, CRAB_UP, PAL)
    if state == "late":
        for dx, dy in ((11, 0), (11, 1), (29, 1), (29, 2), (30, 5), (30, 6)):
            p.set(x + dx, y + dy, SWEAT)
    # desk top and front
    p.rect(x, y + 10, x + 31, y + 10, CASE3)
    p.rect(x, y + 11, x + 31, y + 11, DESK)
    p.rect(x + 1, y + 12, x + 30, y + 16, DESK2)
    p.rect(x + 2, y + 17, x + 3, y + 19, DESK2)
    p.rect(x + 28, y + 17, x + 29, y + 19, DESK2)
    # monitor on the left of the desk, screen toward us
    p.rect(x + 1, y + 1, x + 9, y + 8, CASE)
    p.rect(x + 9, y + 2, x + 9, y + 8, CASE2)
    p.rect(x + 4, y + 9, x + 6, y + 9, CASE2)
    screen = {"busy": MINT, "asleep": SCR, "late": AMBER, "broke": RED}[state]
    p.rect(x + 2, y + 2, x + 8, y + 7, SCR if state != "broke" else (90, 20, 32))
    if state == "busy":
        for i, ln in enumerate((5, 3, 6, 2)):
            p.rect(x + 3, y + 3 + i, x + 2 + ln, y + 3 + i, MINT)
    elif state == "late":
        p.rect(x + 5, y + 3, x + 5, y + 5, AMBER)
        p.rect(x + 5, y + 5, x + 7, y + 5, AMBER)
        p.set(x + 4, y + 2, AMBER)
        p.set(x + 6, y + 2, AMBER)
    elif state == "broke":
        for k in range(5):
            p.set(x + 3 + k, y + 3 + k * 4 // 5, screen)
            p.set(x + 7 - k, y + 3 + k * 4 // 5, screen)
    p.set(x + 8, y + 8, {"busy": MINT, "asleep": (40, 70, 56), "late": AMBER, "broke": RED}[state])  # power light
    p.text(x + (32 - text_width(name)) // 2, y + 21, name, RED if state == "broke" else INK)


MANAGER = [
    ".oo..........",
    "oqqo.oo.oo...",
    "oqqo.ow.ow...",
    ".oqookookoo..",
    "..oqpppppppo.",
    "..opqqqqqqpo.",
    "..oPpppppPpo.",
    "...r.r..r.r..",
    "..r..r..r..r.",
]


def manager(p, x, y):
    p.sprite(x, y, MANAGER, PAL)
    p.rect(x + 11, y + 2, x + 16, y + 9, CASE)  # clipboard
    p.rect(x + 13, y + 1, x + 14, y + 2, CASE2)
    for i in range(3):
        p.rect(x + 12, y + 4 + i * 2, x + 15, y + 4 + i * 2, CASE2)
    p.text(x - 7, y + 12, "MANAGER", INK)


VISITOR = ["...ooo...", "..ovvvo..", "..owvwo..", "..okvko..", "..ovvvo..", ".oVvvvVo.", "oVvvvvvVo", "oVvvvvvVo",
           ".oVvvvVo.", "..oV.Vo..", "..oo.oo.."]


def doorway(p, waiting):
    x0 = 192
    p.rect(x0, 20, x0 + 31, 97, (14, 20, 16))
    p.rect(x0, 18, x0 + 31, 19, CASE2)
    p.rect(x0, 18, x0 + 1, 97, CASE2)
    p.rect(x0 + 30, 18, x0 + 31, 97, CASE2)
    pal = {"o": OUT, "v": VISIT, "V": VISIT2, "w": WHITE, "k": EYE}
    for i in range(min(waiting, 3)):
        p.sprite(x0 + 3 + (i % 2) * 14, 48 + (i // 2) * 18 + (i % 2) * 8, VISITOR, pal)
    if waiting > 3:
        p.text(x0 + 6, 88, f"+{waiting - 3}", INK)
    label = "WAITING" if waiting else "NOBODY"
    p.text(x0 + (32 - text_width(label)) // 2, 101, label, INK if waiting else DIM)


def window(p):
    """A window on the back wall with the Black Sun: a black disc with a green ring."""
    x0, y0 = 70, 4
    p.rect(x0, y0, x0 + 40, y0 + 22, CASE2)
    p.rect(x0 + 2, y0 + 2, x0 + 38, y0 + 20, (4, 12, 9))
    cx, cy, r = x0 + 20, y0 + 11, 7
    for y in range(y0 + 2, y0 + 21):
        for x in range(x0 + 2, x0 + 39):
            d = ((x - cx) ** 2 + (y - cy) ** 2) ** .5
            if d <= r - 1.5:
                p.set(x, y, (0, 0, 0))
            elif d <= r + .5:
                p.set(x, y, MINT)
            elif d <= r + 2.5 and (x + y) % 2 == 0:
                p.set(x, y, (40, 110, 80))


def draw(crews, waiting):
    """crews: [(name, state)] up to 8, read left to right, top row first. waiting: people waiting on us."""
    p = Pic()
    for y in range(H):  # back wall with the Black Sun grid, then the floor
        for x in range(W):
            if y < 30:
                p.px[y][x] = GRID if (x % 12 == 0 or y % 12 == 0) else BG2
            else:
                p.px[y][x] = FLOOR2 if ((x // 8) + (y // 8)) % 2 else FLOOR
    p.rect(0, 30, W - 1, 30, CASE2)
    window(p)
    for i, (name, state) in enumerate(crews[:8]):
        desk(p, COLS[i % 4], ROWS[i // 4] - 6, name, state if state in STATES else "asleep")
    manager(p, 166, 58)
    doorway(p, waiting)
    return p
