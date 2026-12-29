#!/bin/bash
# Roda NO SERVIDOR, chamado pelo publicar.py. Nao toca em bot.db, token.txt, bot.log nem cloudflared.
# uso: instalar.sh <versao> [--so-testar]
set -euo pipefail
novo=$(cd "$(dirname "$0")/.." && pwd)
bot=$HOME/bot
versao=$1

cd "$novo"
echo "== testes no servidor"
python3 -X utf8 -m unittest test_bot
rm -rf __pycache__ bot.db bot.log
if [ "${2:-}" = "--so-testar" ]; then
  echo "== so teste: nada foi trocado no bot"
  exit 0
fi

no_ar() {  # ligado, sem ter caido e religado
  sleep 15
  systemctl is-active --quiet oddnamira && [ "$(systemctl show oddnamira -p NRestarts --value)" = 0 ]
}

copia=$HOME/copias/$(date +%Y%m%d-%H%M%S)
mkdir -p "$copia"
(cd "$bot" && tar --exclude='./bot.db*' --exclude='./bot.log*' --exclude=./token.txt --exclude=./cloudflared --exclude=./__pycache__ -cf - .) | tar -xf - -C "$copia"
echo "== copia da versao anterior em $copia"

cp -r "$novo"/. "$bot"/
echo "$versao" > "$bot/versao.txt"
sudo systemctl restart oddnamira
if no_ar; then
  echo "== no ar: $versao"
else
  echo "== FALHOU: voltando a versao anterior"
  tail -20 "$bot/bot.log" || true
  cp -r "$copia"/. "$bot"/
  sudo systemctl restart oddnamira
  no_ar && echo "== versao anterior de volta no ar" || echo "== ATENCAO: o bot continua fora do ar"
  exit 1
fi
