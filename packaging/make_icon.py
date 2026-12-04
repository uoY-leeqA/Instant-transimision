"""Render the app icon from a two-finger silhouette and teleport streaks."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ASSETS = Path(__file__).resolve().parents[1] / 'assets'
SIZE = 1024

shape = [
    (235, 793), (251, 705), (281, 664), (367, 631), (411, 602), (416, 566),
    (390, 541), (374, 500), (365, 437), (350, 404), (341, 362), (351, 323),
    (375, 286), (419, 262), (444, 224), (474, 242), (511, 226), (538, 250),
    (571, 258), (590, 293), (617, 318), (627, 358), (618, 387),
    (574, 386), (525, 370), (510, 380), (516, 396), (576, 415),
    (521, 404), (510, 417), (519, 431), (590, 455), (613, 490),
    (647, 505), (674, 515), (725, 564), (709, 623), (625, 563),
    (607, 547), (571, 535), (571, 554), (550, 581), (555, 610),
    (631, 640), (682, 661), (716, 714), (720, 753), (755, 671),
    (720, 607), (744, 570), (787, 620), (818, 681), (807, 751),
    (775, 793),
]
streaks = [
    (233, 240, 450, 3), (259, 537, 895, 6), (287, 164, 385, 4),
    (311, 340, 674, 4), (347, 516, 870, 8), (378, 155, 323, 5),
    (406, 489, 908, 3), (449, 174, 296, 4), (485, 592, 916, 6),
    (523, 124, 286, 6), (555, 285, 368, 4), (596, 507, 877, 4),
    (626, 175, 399, 3), (660, 145, 286, 5), (690, 398, 758, 4),
    (718, 193, 490, 6), (756, 311, 533, 4), (784, 392, 838, 6),
    (818, 249, 512, 5), (848, 533, 856, 3),
]

icon = Image.new('RGBA', (SIZE, SIZE))
draw = ImageDraw.Draw(icon)
draw.rounded_rectangle((58, 58, 966, 966), radius=202, fill='#10172b', outline='#34435c', width=5)
draw.polygon(shape, fill='#18273d')

trace = Image.new('RGBA', icon.size)
painter = ImageDraw.Draw(trace)
for x, y0, y1, width in streaks:
    painter.line((x, y0, x, y1), fill=(129, 215, 251, 116), width=width)
painter.line(shape, fill='#e8fdff', width=9, joint='curve')
icon = Image.alpha_composite(icon, trace.filter(ImageFilter.GaussianBlur(16)))
icon = Image.alpha_composite(icon, trace)
icon.save(ASSETS / 'instant-transmission.png')
icon.save(ASSETS / 'instant-transmission.icns')
