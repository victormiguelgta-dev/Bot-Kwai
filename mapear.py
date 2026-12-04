"""
Mapeador de telas do Kwai.

Em cada tela do fluxo de postagem, aperte Enter no terminal.
O script salva um print e a lista de botões/campos em ./mapa/.
No final, gera mapa/RESUMO.txt para mandar ao Claude.

Uso:
  ~/kwai-bot-venv/bin/python mapear.py
"""
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import uiautomator2 as u2

PASSOS = [
    "Tela inicial do Kwai (feed), com o botão + visível",
    "Depois de tocar no + (tela de câmera/criar)",
    "Galeria aberta, mostrando o vídeo teste-bot.mp4",
    "Depois de selecionar o vídeo (tela de edição / Próximo)",
    "Tela seguinte, se tiver outro Próximo (senão, aperte Enter de novo)",
    "Tela da legenda e do botão Publicar (NÃO publique)",
]

OUT = Path("mapa")
OUT.mkdir(exist_ok=True)


def elementos(xml_text):
    linhas = []
    root = ET.fromstring(xml_text)
    for n in root.iter("node"):
        a = n.attrib
        txt, rid, desc = a.get("text", ""), a.get("resource-id", ""), a.get("content-desc", "")
        clicavel = a.get("clickable") == "true"
        editavel = a.get("class", "").endswith("EditText")
        if not (txt or desc or clicavel or editavel):
            continue
        linhas.append(
            f"[{'CLIQUE' if clicavel else '      '}{' EDIT' if editavel else ''}] "
            f"text='{txt}' | id='{rid}' | desc='{desc}' | "
            f"class={a.get('class', '').split('.')[-1]} | bounds={a.get('bounds', '')}"
        )
    return linhas


def main():
    d = u2.connect()
    info = d.info
    print(f"Conectado: {d.serial}  tela {info['displayWidth']}x{info['displayHeight']}")
    resumo = [f"Aparelho: {d.serial} | tela {info['displayWidth']}x{info['displayHeight']}"]

    for i, passo in enumerate(PASSOS, 1):
        input(f"\n[{i}/{len(PASSOS)}] Deixe o celular em: {passo}\n   e aperte Enter...")
        time.sleep(1)
        app = d.app_current()
        d.screenshot(str(OUT / f"passo{i}.png"))
        xml_text = d.dump_hierarchy()
        (OUT / f"passo{i}.xml").write_text(xml_text, encoding="utf-8")
        els = elementos(xml_text)
        bloco = [f"\n===== PASSO {i}: {passo} =====", f"app: {app.get('package')} / {app.get('activity')}"] + els
        (OUT / f"passo{i}.txt").write_text("\n".join(bloco), encoding="utf-8")
        resumo += bloco
        print(f"   salvo: mapa/passo{i}.png e mapa/passo{i}.txt ({len(els)} elementos)")

    (OUT / "RESUMO.txt").write_text("\n".join(resumo), encoding="utf-8")
    print("\nPronto! Mande o arquivo mapa/RESUMO.txt (e os prints, se puder) para o Claude.")


if __name__ == "__main__":
    main()
