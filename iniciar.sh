#!/bin/bash
# Abre o Cortei: liga o servidor (se ainda não estiver ligado) e abre a tela no navegador.
cd "$(dirname "$0")"
PORTA=8765
if ! curl -s -o /dev/null "http://127.0.0.1:$PORTA/api/status"; then
  nohup .venv/bin/python -m uvicorn servidor:app --host 127.0.0.1 --port $PORTA > logs/servidor.log 2>&1 &
  for i in $(seq 1 30); do
    curl -s -o /dev/null "http://127.0.0.1:$PORTA/api/status" && break
    sleep 1
  done
fi
xdg-open "http://127.0.0.1:$PORTA" >/dev/null 2>&1 &
