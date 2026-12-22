import tkinter as tk, time
from tkinter import ttk
from PIL import ImageGrab
r = tk.Tk(); r.geometry('+50+50'); r.attributes('-topmost', True); print('SONDA tk', r.tk.call('info', 'patchlevel'))
e = ttk.Style(); print('SONDA tema', e.theme_use(), e.theme_names())
for tema in ('clam', 'default'):
    e.theme_use(tema)
    for n, estado in enumerate(('user1', 'user2', 'user3', 'user4', 'user5', 'user6', 'open', 'leaf', 'selected', 'alternate', 'active', 'focus', 'hover', 'background')):
        no, si = tk.PhotoImage(master=r, width=16, height=16), tk.PhotoImage(master=r, width=16, height=16)
        no.put('#0000ff', to=(0, 0, 16, 16)); si.put('#ff0000', to=(0, 0, 16, 16))
        nombre = f'P{tema}{n}.punta'
        try:
            e.element_create(nombre, 'image', no, (estado, si))
        except tk.TclError as x:
            print('SONDA', tema, estado, 'no existe'); continue
        e.layout(f'P{tema}{n}.Treeview.Item', [(nombre, {'side': 'left'})])
        e.layout(f'P{tema}{n}.Treeview', [('Treeview.treearea', {'sticky': 'nsew'})])
        e.layout('Item', [(nombre, {'side': 'left'})])
        t = ttk.Treeview(r, show='tree', height=4, style=f'P{tema}{n}.Treeview'); t.pack()
        a = t.insert('', 'end', text='abierta', open=True); t.insert(a, 'end', text='hoja')
        c = t.insert('', 'end', text='cerrada'); t.insert(c, 'end', text='x')
        r.update(); time.sleep(.15); r.update()
        im = ImageGrab.grab(); out = []
        for item in (a, t.get_children(a)[0], c):
            b = t.bbox(item); xs = [im.getpixel((t.winfo_rootx() + x, t.winfo_rooty() + b[1] + b[3] // 2))[:3] for x in range(0, 60)]
            out.append('SI' if (255, 0, 0) in xs else 'no' if (0, 0, 255) in xs else '?')
        print('SONDA', tema, estado, 'abierta/hoja/cerrada:', out)
        t.destroy()
