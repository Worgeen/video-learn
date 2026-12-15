# video-learn

Plugin do Claude Code com a skill **video-learn**: assiste e resume vídeos (arquivo local ou link do YouTube, Shorts, Instagram Reels, TikTok e outros sites aceitos pelo yt-dlp) gastando poucos tokens. Detecta as cenas, transcreve o áudio, lê o texto na tela e monta grades com as imagens.

## Instalar

No Claude Code:

```
/plugin marketplace add Worgeen/worgeen-skills
/plugin install video-learn@worgeen-skills
```

Ou pelo app: **Plugins → Add marketplace → `Worgeen/worgeen-skills`**, e depois instale o plugin **video-learn**.

## Requisitos

- Python 3.9+ com: `faster-whisper`, `scenedetect[opencv]`, `rapidocr-onnxruntime`, `pillow`, `yt-dlp`
- `ffmpeg`

A skill **nunca instala nada**. No primeiro uso ela pede licença para verificar se o computador tem esses itens. Se faltar algo, ela mostra o que falta e o comando para você instalar. Quando tudo estiver certo, ela pergunta o seu idioma nativo, onde salvar as anotações e se você quer usar a placa de vídeo, e guarda as escolhas em `~/.claude/video-learn.json`. Para refazer essa configuração, apague esse arquivo.

Na primeira transcrição pelo processador, o modelo de fala Whisper "small" (cerca de 500 MB) é baixado uma vez. A skill avisa antes.

## Placa de vídeo (opcional)

Com o [whisper.cpp](https://github.com/ggml-org/whisper.cpp) instalado, a transcrição roda na placa de vídeo (AMD, Intel, NVIDIA ou Apple Silicon) e pode usar um modelo maior, que acerta mais nomes. A skill pede licença para ver a placa, recomenda um modelo de acordo com a marca e a memória dela, deixa você escolher e mostra os comandos para você rodar. Se a placa falhar, a skill avisa e pergunta se você quer continuar no processador ou tentar resolver. Detalhes em [GPU.md](skills/video-learn/GPU.md).

## Idioma

O idioma do vídeo é detectado automaticamente. A transcrição e o resumo ficam no idioma do vídeo; só o nome do arquivo de resumo segue o seu idioma (`resumo.md`, `summary.md`...). Para traduzir, é só pedir.
