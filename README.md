<div align="center">

<img src="docs/assets/logo.png" width="112" alt="AutoShorts logo" />

# AutoShorts

**The free, private clip studio for Hindi, Hinglish and English creators.**

Turn long videos into Shorts and Reels with AI that runs on your own computer. No subscription, no per-minute credits, no uploads to anyone's cloud.

**[⬇ Download for Mac](https://github.com/shubhxtech/AutoShorts/releases/latest)** &nbsp;·&nbsp; **[Run with Docker on Windows or Linux](#quick-start)**

<p>
  <img alt="macOS" src="https://img.shields.io/badge/macOS-Apple%20Silicon-000000?logo=apple&logoColor=white" />
  <img alt="Windows" src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?logo=windows&logoColor=white" />
  <img alt="Linux" src="https://img.shields.io/badge/Linux-supported-FCC624?logo=linux&logoColor=black" />
  <img alt="Python" src="https://img.shields.io/badge/python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white" />
  <a href="https://github.com/shubhxtech/AutoShorts/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/shubhxtech/AutoShorts/actions/workflows/ci.yml/badge.svg" /></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-22C55E" /></a>
  <img alt="Local AI" src="https://img.shields.io/badge/AI-100%25%20local-FF2E63" />
  <a href="https://github.com/shubhxtech/AutoShorts/stargazers"><img alt="GitHub stars" src="https://img.shields.io/github/stars/shubhxtech/AutoShorts?style=social" /></a>
</p>

<img src="docs/assets/before-after.gif" width="860" alt="A widescreen video next to the vertical clips AutoShorts made from it, captioned in Hindi, Hinglish and English" />

<sub>One Hindi video in, one clip out, captions in three scripts. A few misheard words were corrected in the editor. Footage: NASA, which doesn't endorse AutoShorts; the voice is one of AutoShorts' own.</sub>

</div>

---

## What it does

Drop in a podcast or long video you have the rights to, or paste its link. AutoShorts finds the moments worth clipping, edits each one into a 9:16 short with the style top creators use, checks the result, and schedules it to your YouTube and Instagram accounts. Or give it a topic and it makes an original faceless video from scratch.

<table>
<tr>
<td width="50%">

**🎬 Clips from long videos**

- Finds complete moments (a hook question *and* its full answer), not random 30-second slices
- Ask for what you want: a topic, a length, how many clips, or only one part of the video
- Switch a Hindi clip's captions between Devanagari, Hinglish and English in one click
- Save a brief for each show: what you want, and what to never pick
- Search the transcript and turn any passage into a clip
- 15 looks, plus your own logo, colour and font
- Follows whoever is speaking, with split-screen for two-person shots
- Animated captions, hook title on frame one, punch-ins on stressed words, jump cuts that remove dead air

</td>
<td width="50%">

**🤖 Faceless studio**

- 7 formats: story, top-N countdown, rapid facts, quiz, would-you-rather, text story and quote
- Fact-checked scripts grounded in Wikipedia, or your own script
- Natural narrator voices and consistent characters, generated locally
- Storyboard editor: fix a line or redraw one picture without redoing the video

</td>
</tr>
<tr>
<td>

**⚡ Edit without waiting**

- Delete words in the transcript and that footage is cut from the video
- An editing timeline: scrub, frame-step, change speed, and see captions, cuts and overlays on their own tracks
- Drag-to-trim handles that snap to words
- Captions, hook and titles update instantly in the preview
- Changing the edit style takes seconds, not a full re-render
- Download the MP4, plus SRT or VTT subtitles timed to your final cut

</td>
<td>

**📈 Post and learn**

- Multiple YouTube channels and Instagram accounts through the official APIs
- Best-time scheduling per account, A/B variants, and a model that learns what performs
- Comment replies and comment-to-DM funnels for affiliate links

</td>
</tr>
</table>

## Why AutoShorts

| | Cloud clipping tools | AutoShorts |
|---|---|---|
| Cost | Monthly plans with minute or credit limits | Free and open source |
| Privacy | Your videos are uploaded to their servers | Nothing leaves your machine |
| Faceless videos | Usually a separate paid product | Built in, 7 formats |
| Hindi captions | Varies by tool and plan | Devanagari, Hinglish and English, switchable per clip |
| Control | Their styles, their limits | Every step is editable, and the code is yours |

## Screenshots

<table>
<tr>
<td width="50%"><img src="docs/assets/screenshot-review.jpg" alt="Review queue with live caption editing" /><p align="center"><sub>Editor: switch the caption script, edit text live, drag to trim</sub></p></td>
<td width="50%"><img src="docs/assets/screenshot-faceless.jpg" alt="Faceless studio format picker" /><p align="center"><sub>Faceless studio: pick a format, give a topic</sub></p></td>
</tr>
<tr>
<td><img src="docs/assets/screenshot-looks.jpg" alt="Gallery of caption looks" /><p align="center"><sub>Looks: pick a style, add your logo, colour and font</sub></p></td>
<td><img src="docs/assets/screenshot-transcript.jpg" alt="Video page with a searchable transcript" /><p align="center"><sub>Transcript: search it, drag over a passage, clip it</sub></p></td>
</tr>
<tr>
<td><img src="docs/assets/screenshot-storyboard.jpg" alt="Storyboard editor" /><p align="center"><sub>Storyboard: edit lines, redraw single shots</sub></p></td>
<td><img src="docs/assets/screenshot-home.jpg" alt="Home page" /><p align="center"><sub>Home: paste a link, see what needs you</sub></p></td>
</tr>
</table>

## Quick start

**Mac app (Apple silicon)**

1. Install [Homebrew](https://brew.sh) if you don't have it. AutoShorts uses it to install Python and ffmpeg.
2. Download `AutoShorts.dmg` from the [latest release](https://github.com/shubhxtech/AutoShorts/releases/latest) and drag AutoShorts to Applications.
3. Open it. The app isn't signed with a paid Apple certificate, so macOS blocks the first launch: go to **System Settings → Privacy & Security** and click **Open Anyway**.

The first launch installs the engine, which takes a few minutes.

**Docker (Windows and Linux)**

```bash
git clone https://github.com/shubhxtech/AutoShorts.git
cd AutoShorts
docker compose up -d
```

This starts AutoShorts and a local LLM (Ollama) side by side, and downloads the model in the background on the first run. Drag videos onto the dashboard, or put large ones in `imports/` and add them as `/imports/<file>`. With an NVIDIA GPU, uncomment the `deploy` block in `docker-compose.yml`.

**macOS / Linux (from source)**

```bash
git clone https://github.com/shubhxtech/AutoShorts.git
cd AutoShorts
make setup && make up
```

This needs Python 3.11 or 3.12 and Node 20.

On Linux, also install [Ollama](https://ollama.com) and run `ollama pull qwen3:8b`, plus the libraries text rendering needs: `sudo apt install ffmpeg libegl1 libgl1 libfontconfig1`.

**Windows without Docker** (PowerShell, in the repository folder)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
scripts\start_windows.bat
```

Then open **http://localhost:3000**. Models download automatically the first time they're needed. The **Home** page lists anything still missing and how to fix it; `autoshorts doctor` prints the same in a terminal. No footage handy? Click **Make clips from the sample** on the Home page.

### Use it from Claude, Cursor or any MCP client

AutoShorts ships an [MCP](https://modelcontextprotocol.io) server, so an AI assistant can make clips and faceless videos for you, still entirely on your machine. With AutoShorts running, add it to your client's config:

```json
{
  "mcpServers": {
    "autoshorts": { "command": "autoshorts", "args": ["mcp"] }
  }
}
```

If you installed natively, use the full path to the command, for example `/path/to/AutoShorts/backend/.venv/bin/autoshorts` (on Windows, `backend\.venv\Scripts\autoshorts.exe`). With Docker, use `"command": "docker", "args": ["compose", "exec", "-T", "autoshorts", "autoshorts", "mcp"]` from the repository folder.

Then ask things like *"Make 3 Hindi faceless videos about UPI fraud"* or *"Find five clips about pricing in this podcast episode"*. The assistant can check status, list clips, edit hooks and titles, and approve or reject. The rights check and the review step apply exactly as in the dashboard, and nothing is posted until a clip is approved.

Tools: `status`, `make_clips`, `find_more_clips`, `make_faceless_video`, `faceless_formats`, `list_clips`, `edit_clip`, `approve_clips`, `reject_clips`, `list_accounts`, `scheduled_posts`.

### Requirements

| | macOS | Windows / Linux |
|---|---|---|
| Hardware | Apple Silicon (M1 or newer) | Any 64-bit PC; an NVIDIA GPU (8 GB+) makes faceless images fast |
| RAM | 16 GB recommended (8 GB with the smaller model) | 16 GB recommended |
| Disk | About 20 GB for models | Same |

## How it works

```
link -> download -> transcribe (Whisper) -> align every word (wav2vec2) -> find moments (local LLM)
     -> render a master once -> assemble variants in seconds -> quality checks
     -> review with live text -> burn text on approve -> schedule -> publish -> learn from views
```

Everything runs on local models: Whisper for speech, Qwen for writing and judgement, Qwen3-TTS and Kokoro for voices, and Z-Image-Turbo for pictures. On Windows and Linux the language model runs through Ollama or LM Studio. The full architecture, with diagrams, is in [tech-stack/](tech-stack/README.md).

## Connecting accounts

- **YouTube**: create a Google Cloud OAuth client, upload its `client_secret.json` in Settings, then **Pages → Connect YouTube**.
- **Instagram**: use a professional account and paste a long-lived Meta token under **Pages → Connect Instagram**.

Tokens stay on your machine. See [Publishing](tech-stack/06-publishing-and-learning.md) for details and API limits.

## Privacy and network access

All AI runs on your machine: transcripts, scripts, voices and images are never sent to an AI service. AutoShorts does go online for a few specific things:

| When | What it contacts |
|---|---|
| First use of each model | Hugging Face, to download the model once |
| You paste a link | The video's site, via yt-dlp, to download it |
| Faceless video with fact-checking on | Wikipedia's public API, for source facts |
| Publishing and analytics | YouTube and Instagram's official APIs, for accounts you connect |
| Instagram accounts using Instagram Login | A temporary Cloudflare tunnel, which serves only that one signed clip link for a few minutes |

The dashboard listens on `127.0.0.1` only (in Docker, the port is published to `127.0.0.1` only). Every API request needs a per-install access token, kept in your data folder, and requests addressed to any other host name are rejected.

## Roadmap

- [x] Clips with speaker tracking, captions and live editing
- [x] Faceless studio with 7 formats and a storyboard editor
- [x] Windows and Linux support
- [x] Mac app download
- [x] Clips by topic, length and time range
- [x] Edit by deleting words, SRT and VTT export
- [x] A saved brief per show, and clips picked from the transcript
- [x] Looks with your logo, colour and font
- [x] Captions in Devanagari, Hinglish or English
- [ ] Windows installer
- [ ] Square and landscape clips
- [ ] TikTok publishing
- [x] Docker image (`docker compose up`)
- [x] MCP server for Claude, Cursor and other AI assistants
- [ ] Batch mode: a list of topics or links in, a review queue out
- [ ] Motion-explainer faceless format (animated data cards)
- [ ] Optional free stock B-roll (Pexels, Pixabay)
- [ ] More caption styles and faceless formats (vote in [Discussions](https://github.com/shubhxtech/AutoShorts/discussions))

## Contributing

Issues, ideas and pull requests are welcome. Windows and NVIDIA testers are especially helpful right now. See [CONTRIBUTING.md](CONTRIBUTING.md).

If AutoShorts saves you a subscription, a ⭐ helps other creators find it.

## Responsible use

AutoShorts is for content you own or have permission to use. Every source needs a rights record, credits are kept, and publishing goes through official platform APIs only.

## License

[MIT](LICENSE). The AI models AutoShorts downloads have their own licenses; check them before commercial use.

## Acknowledgements

Built on great open models and tools: [Whisper](https://github.com/openai/whisper), [Qwen](https://github.com/QwenLM), [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS), [Kokoro](https://huggingface.co/hexgrad/Kokoro-82M), [Z-Image](https://huggingface.co/Tongyi-MAI/Z-Image-Turbo), [MLX](https://github.com/ml-explore/mlx), [Ollama](https://ollama.com), [FFmpeg](https://ffmpeg.org), [OpenCV](https://opencv.org) and [Skia](https://skia.org).
