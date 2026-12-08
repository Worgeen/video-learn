# video-learn

Plugin do Claude Code com a skill **video-learn**: assiste e resume vídeos (arquivo local ou link do YouTube, Shorts, Instagram Reels, TikTok e outros sites aceitos pelo yt-dlp) gastando poucos tokens. Detecta as cenas, transcreve o áudio, lê o texto na tela e monta grades com as imagens.

## Instalar

No Claude Code:

```
/plugin marketplace add Worgeen/video-learn
/plugin install video-learn@video-learn
```

Ou pelo app: **Plugins → Add marketplace → `Worgeen/video-learn`**, e depois instale o plugin **video-learn**.

## Requisitos

- Python 3.9+ com: `faster-whisper`, `scenedetect[opencv]`, `rapidocr-onnxruntime`, `pillow`, `yt-dlp`
- `ffmpeg`

A skill **nunca instala nada**. No primeiro uso ela pede licença para verificar se o computador tem esses itens. Se faltar algo, ela mostra o que falta e o comando para você instalar. Quando tudo estiver certo, ela pergunta onde salvar as anotações e guarda as escolhas em `~/.claude/video-learn.json`. Para refazer essa configuração, apague esse arquivo.

Na primeira transcrição, o modelo de fala Whisper "small" (cerca de 500 MB) é baixado uma vez. A skill avisa antes.
