#!/bin/bash
# Instala tudo o que o bot precisa. Rode de dentro da pasta bot-kwai:  bash instalar.sh
set -e
cd "$(dirname "$0")"

echo "== 1/4 Programas do sistema (pede sua senha) =="
sudo apt update
sudo apt install -y ffmpeg adb python3-venv python3-pip fonts-dejavu-core fonts-noto-color-emoji curl

echo "== 2/4 Ambiente Python do bot (.venv) =="
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt

echo "== 3/4 Pastas =="
mkdir -p videos/prontos videos/postados videos/erro videos/baixados logs

echo "== 4/4 Celular =="
if adb devices | grep -qw device; then
  echo "Celular encontrado, instalando o agente de automação nele..."
  .venv/bin/python -m uiautomator2 init
else
  echo "Nenhum celular conectado agora. Depois de ligar o cabo e permitir a depuração USB, rode:"
  echo "   .venv/bin/python -m uiautomator2 init"
fi

echo "== Atalho Cortei (menu e área de trabalho) =="
chmod +x iniciar.sh
ICONE="$(pwd)/assets/logo.png"
ATALHO="[Desktop Entry]
Type=Application
Name=Cortei
Comment=Criar e postar cortes no Kwai
Exec=bash \"$(pwd)/iniciar.sh\"
Icon=$ICONE
Terminal=false
Categories=AudioVideo;"
mkdir -p ~/.local/share/applications
echo "$ATALHO" > ~/.local/share/applications/cortei.desktop
DESK="$(xdg-user-dir DESKTOP 2>/dev/null || echo ~/Desktop)"
if [ -d "$DESK" ]; then
  echo "$ATALHO" > "$DESK/cortei.desktop"
  chmod +x "$DESK/cortei.desktop"
  gio set "$DESK/cortei.desktop" metadata::trusted true 2>/dev/null || true
fi

echo
echo "Pronto! Abra o Cortei pelo ícone na área de trabalho ou no menu."
