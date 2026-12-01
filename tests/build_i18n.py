"""把 i18n 目录下的 ok.po 编译成 ok.mo。

用法：``python tests/build_i18n.py``
"""

import os

from babel.messages.mofile import write_mo
from babel.messages.pofile import read_po


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
I18N = os.path.join(ROOT, 'i18n')


def main():
    compiled = 0
    for language in sorted(os.listdir(I18N)):
        po_path = os.path.join(I18N, language, 'LC_MESSAGES', 'ok.po')
        if not os.path.isfile(po_path):
            continue
        mo_path = po_path[:-3] + '.mo'
        with open(po_path, 'rb') as po_file:
            catalog = read_po(po_file)
        with open(mo_path, 'wb') as mo_file:
            write_mo(mo_file, catalog)
        print(f'{language}: {po_path} -> {mo_path}')
        compiled += 1
    print(f'共编译 {compiled} 个语言包')


if __name__ == '__main__':
    main()
