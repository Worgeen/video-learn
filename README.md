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

- Python 3.10+ com: `faster-whisper`, `scenedetect[opencv]`, `rapidocr-onnxruntime`, `pillow`, `yt-dlp`
- `ffmpeg` no PATH

O `SKILL.md` usa caminhos do computador do autor (`D:/Dev/...`, `D:/Conhecimento/videos`). Ajuste-os para o seu.
