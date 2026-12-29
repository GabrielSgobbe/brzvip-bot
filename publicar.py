"""Manda para o servidor da Oracle a versao que esta na main do GitHub.

  py publicar.py               testa, publica e reinicia o bot
  py publicar.py --so-testar   testa tudo, inclusive no servidor, sem trocar nada

Precisa do servidor.txt (fora do Git), com uma linha:  usuario@endereco caminho-da-chave
"""
import subprocess
import sys
from pathlib import Path

PASTA = Path(__file__).resolve().parent
# so o que o bot usa; arquivo novo do bot que nao for .py na raiz precisa entrar aqui
ARQUIVOS = [":(glob)*.py", "app.html", "config.json", "logo.png", "logo-app.png", "logo-transparente.png", "casas", "fontes", "servidor"]


def git(*a):
    return subprocess.run(["git", *a], cwd=PASTA, check=True, capture_output=True, text=True, encoding="utf-8").stdout.strip()


def main():
    so_testar = "--so-testar" in sys.argv
    ficha = PASTA / "servidor.txt"
    if not ficha.exists():
        sys.exit("Falta o servidor.txt: so quem tem a chave do servidor publica.")
    destino, chave = ficha.read_text(encoding="utf-8").strip().split(maxsplit=1)

    if git("status", "--porcelain"):
        sys.exit("Tem mudanca sem commit. Faca o commit (ou desfaca) antes de publicar.")
    if git("branch", "--show-current") != "main":
        sys.exit("So a main vai para o servidor. Rode: git switch main")
    git("fetch", "origin", "main")
    if git("rev-parse", "HEAD") != git("rev-parse", "origin/main"):
        sys.exit("Sua main esta diferente da do GitHub. Rode git pull (ou git push) antes de publicar.")

    print("== testes neste computador", flush=True)
    if subprocess.run([sys.executable, "-X", "utf8", "-m", "unittest", "test_bot"], cwd=PASTA).returncode:
        sys.exit("Os testes falharam. Nada foi publicado.")

    versao = git("rev-parse", "--short", "HEAD")
    pacote = subprocess.run(["git", "archive", "--format=tar", "HEAD", "--", *ARQUIVOS], cwd=PASTA, check=True, capture_output=True).stdout
    remoto = ("rm -rf ~/publicar && mkdir ~/publicar && tar -xf - -C ~/publicar && "
              f"bash ~/publicar/servidor/instalar.sh {versao}" + (" --so-testar" if so_testar else ""))
    print(f"== enviando {versao}", flush=True)
    sys.exit(subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-i", str(Path(chave).expanduser()), destino, remoto],
                            input=pacote).returncode)


if __name__ == "__main__":
    main()
