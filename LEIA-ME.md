# Cortei — criar e postar cortes no Kwai

**Uso normal: abra pelo ícone "Cortei" na área de trabalho.** Tudo abaixo também funciona pela tela.
Para abrir sem o ícone: bash iniciar.sh


    link/arquivo -> baixar -> transcrever -> IA escolhe trechos + título + legenda + hashtags
                 -> template Cine -> videos/prontos/ -> bot posta no celular

## Instalar (1 vez)
    sudo apt install ffmpeg -y
    cd ~/bot-kwai
    bash instalar.sh

Logo: troque assets/logo.png pela logo da conta e ajuste "arroba" no config.json.

IA (Claude): crie uma chave em console.anthropic.com e rode antes de usar:
    export ANTHROPIC_API_KEY="sua-chave"
(para não digitar sempre: coloque essa linha no fim do ~/.bashrc)
Sem chave? No config.json use "ia": "nenhum" (divide pelas frases, títulos simples).

## 1) Criar vídeos (pela tela: aba Criar cortes)
1. Cole o link ou envie o arquivo, escolha gênero, emoji e hashtags (menos de 6? o Cortei completa).
2. Modo série: corta em ordem e cada vídeo sai "PARTE 1 · TÍTULO 😱", "PARTE 2 · ...".
3. Clique em Preparar cortes. Quando terminar, abre a aba Revisão.
4. Na Revisão, reescreva os títulos (ou o título da série), ajuste emoji, hashtags e descrição,
   desmarque o que não presta e clique em Montar vídeos.
5. Vídeo que não está em português é barrado (dá pra liberar em Opções avançadas).
6. Depois de montar, o filme original é apagado para economizar disco (a transcrição fica).

Pelo terminal (se quiser):
    .venv/bin/python criar.py "LINK" --quantidade 10 --genero terror --emoji 😱 --hashtags "#zumbi" --serie
    .venv/bin/python criar.py --montar ID_DO_RASCUNHO

Cada corte vira videos/prontos/NNN_titulo.mp4 + .txt (linha 1 descrição, linha 2 hashtags).

## 2) Postar
    .venv/bin/python postar.py --ver      # fila e legendas
    .venv/bin/python postar.py --ensaio   # faz tudo e NÃO publica
    .venv/bin/python postar.py            # publica 1
    .venv/bin/python rodar.py             # automático (Ctrl+C para)

## config.json
- privacidade: "privado" (testes) ou "publico"
- posts_por_dia, janela_inicio/fim, intervalo_minimo_min, variacao_min
- hashtags_padrao (sempre entram)
- criacao: quantidade, duracao_corte, whisper_modelo (tiny/base/small),
  ia (anthropic/ollama/nenhum), logo, arroba, cor_legenda (amarelo/branco/verde)

## Pastas
- videos/baixados/  originais + transcrição (não transcreve 2x)
- videos/prontos/   fila   | videos/postados/  publicados | videos/erro/  falharam
- videos/cortes.jsonl  registro de tudo que foi criado
- logs/bot.log  e prints dos erros

## Gastos com IA
    .venv/bin/python gastos.py            # relatório no terminal
    .venv/bin/python gastos.py --painel   # abre o painel no navegador
config.json -> "orcamento":
- limite_mensal_usd: passou disso, o bot NÃO chama a IA (usa divisão automática)
- max_tokens_entrada_por_video: vídeo maior que isso -> tira os frames e resume a transcrição
- max_tokens_saida_por_video: teto da resposta da IA
- preços e dólar: atualize se mudarem
Cada chamada fica em gastos.jsonl com os tokens reais cobrados.
