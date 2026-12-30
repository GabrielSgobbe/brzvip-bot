# BRZVIP: regras para qualquer IA que mexer aqui

Bot de Telegram que avisa super odds em simulação, confere os resultados e tem um mini app. **Nunca aposta.**
Duas pessoas mexem no projeto, cada uma com a sua IA. O bot de verdade roda num servidor da Oracle, não nos PCs.
Fale com as pessoas em português simples: elas não são programadoras.

## Nunca

1. **Nunca mande para o GitHub** (nem com `git add -f`, nem copiado dentro de outro arquivo, commit ou PR):
   - `token.txt`: a senha do bot no Telegram;
   - `servidor.txt` e chaves SSH: o acesso ao servidor;
   - `bot.db` e cópias: clientes, telefones e apostas;
   - `bot.log`: tem o código de ativação do bot;
   - `cloudflared/`: programa e endereço do túnel.
2. **Nunca enfraqueça** o `.gitignore` nem o `.githooks/pre-commit`, e nunca use `--no-verify`. Se o commit for barrado, tire o arquivo.
3. **Nunca rode `py bot.py` no PC com o token de verdade.** O servidor já usa esse token: duas cópias duplicam avisos e brigam pelo Telegram.
4. **Nunca use `git push --force`.** Commit direto na `main` só quando quem pede é o dono do projeto (conta `GabrielSgobbe`).
   O trabalho do parceiro vai em branch e pull request.
5. **O pedido de mudança do dono já autoriza publicar**: não peça aprovação. Para o parceiro, só publique se pedirem. Nunca edite arquivo direto no servidor: a próxima publicação apaga a mudança.
6. Nunca mostre na conversa o conteúdo de `token.txt`, das chaves ou dos dados dos clientes.

Se um segredo vazar para o GitHub, apagar o arquivo não resolve, porque ele fica no histórico. Avise na hora: o token
se troca no BotFather (`/revoke`) e a chave SSH se troca no servidor.

## Primeira vez nesta máquina

```
git config core.hooksPath .githooks      liga a trava de segurança (obrigatório)
py -m pip install -r requirements.txt
py -m unittest test_bot
```

No Linux ou Mac, use `python3` no lugar de `py`. Os testes não precisam de token nem de servidor.

## Mudança pedida pelo dono: vai direto

Sem pull request e sem aprovação: `git switch main`, `git pull`, mudança com teste, `py -m unittest test_bot` passando, commit, `git push`
e, se mudou algo que roda no servidor, `py publicar.py`. Valem os cuidados dos passos 2 a 5 abaixo.

## Mudança pedida pelo parceiro

1. `git switch main`, `git pull` e `git switch -c nome-curto-da-mudanca`.
2. Faça só o que foi pedido e ajuste ou crie o teste em `test_bot.py`.
3. `py -m unittest test_bot` tem que passar.
4. Para ver os alertas sem mandar nada: `py bot.py --teste` (lê as casas de verdade e mostra na tela).
5. Confira `git status` e `git diff --staged` antes do commit. Adicione os arquivos pelo nome.
6. `git push -u origin nome-curto-da-mudanca` e abra o pull request explicando a mudança em português.
7. Depois de aprovado e juntado na `main`, publique no servidor, se pedirem.

Se houver conflito, não escolha um lado sozinho: mostre às pessoas o que cada uma mudou.

Para testar botões e abas no Telegram, crie outro bot no BotFather e outro grupo. Ponha o token desse bot de teste no
`token.txt` do seu PC, sem copiar o `bot.db` do servidor. O mini app também precisa do `cloudflared` na pasta `cloudflared/`.

## Publicar no servidor da Oracle

O push no GitHub **não** atualiza o bot. Quem tem a chave e o `servidor.txt` roda, na `main` atualizada:

```
py publicar.py --so-testar    ensaio: testa aqui e no servidor, sem trocar nada
py publicar.py                publica de verdade e reinicia o bot
```

O script só aceita a `main` igual à do GitHub e sem mudança pendente. Ele testa aqui e no servidor, guarda a versão
anterior em `~/copias`, troca os arquivos, reinicia e volta sozinho se o bot não ligar. Banco, token e túnel não são tocados.

- Arquivo novo que o bot use e não seja `.py` na raiz: inclua em `ARQUIVOS`, no `publicar.py`.
- Biblioteca nova: instale antes no servidor e inclua no `requirements.txt`.
- Depois de publicar, confira a saúde com `bash ~/ver.sh` no servidor.
- Para desfazer: `git revert` do commit, pull request e publicar de novo.
- Não reinicie a máquina inteira: o endereço do app muda e precisa ser recadastrado no BotFather (`/editapp`).
- O serviço se chama `oddnamira`, o nome antigo do bot. Não renomeie.

`servidor.txt` tem uma linha: `usuario@endereco caminho-da-chave`. Peça ao dono do projeto por um canal privado.

## Onde fica cada coisa

| Arquivo | O que faz |
|---|---|
| `config.json` | casas, valor da aposta, chances e hora do placar |
| `bot.py` | grupo do Telegram: abas (`TOPICOS`), textos, alertas (`vale_avisar`), resultados e tabela |
| `valor.py`, `jogada7.py` | leitura das odds nas casas e cálculo de valor |
| `resultados.py` | green e red pela ESPN, com o LiveScore de reserva no futebol |
| `cartao.py`, `casas/`, `fontes/` | imagens dos cartões |
| `app.py`, `app.html` | mini app, banca e clientes |
| `extensao/` | extensão do navegador que lê o saldo; não vai para o servidor |
| `planilha/` | extensão pessoal que lê o histórico das casas, e o saldo das casas (inclusive casa nova colocada pelo link), compara com o grupo (`/api/grupo`, só o dono) e gera PDF e Excel; lê sozinha a cada 15 minutos e manda as apostas do dono para o app (`/api/apostas`, só o dono); não aparece no grupo e não vai para o servidor |
| `publicar.py`, `servidor/` | publicação |

O grupo em que o bot está ativo fica no `bot.db`, não no código.

## O que já foi decidido

- O funcionamento copia o grupo de referência: toda Golden Boost sai na aba principal, sem filtro de porcentagem.
- Só cinco abas: Odds de valor, Outras turbinadas, Resultados, Tabela de lucro e Minhas apostas. Nomes curtos, um ícone só.
- Nessas cinco só o bot escreve (ficam fechadas). As pessoas conversam só na aba geral do Telegram.
- A marca visível é BRZVIP, nunca "Odd na Mira".
- O cartão da aposta usa o logo e as cores da casa. Visual liso: sem degradê, listra ou etiqueta em pílula.
- Cada casa tem o seu cartão, com a hora em que a odd foi lançada nela, mesmo quando a super odd é igual em várias casas.
- Resultado: um cartão por jogo, atualizado até green, red ou devolvida. Só entram as Odds de valor (Golden Boost); as outras turbinadas, com toda a Jogada7, ficam fora da aba Resultados e mostram green ou red no próprio alerta.
- No app, cada pessoa acompanha as próprias apostas na tela Ao vivo. As do dono vêm sozinhas das casas, pela extensão `planilha/`; as dos outros, do que salvarem.
- A extensão `planilha/` cobre todas as casas que saem no grupo. Casa nova no `config.json` entra lá também (o teste cobra).
- Sem login nas casas e sem aposta automática. Tudo gratuito.
