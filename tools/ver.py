import base64, io, os, sys
from PIL import Image
for n in sorted(os.listdir(sys.argv[1])):
    b = io.BytesIO()
    Image.open(os.path.join(sys.argv[1], n)).convert('RGB').save(b, 'WEBP', quality=88, lossless=n[:2] in ('04', '19', '24'))
    t = base64.b64encode(b.getvalue()).decode()
    for i in range(0, len(t), 4000):
        print('@@', n[:-4], t[i:i + 4000])
