# UI - Ultra Instinct

A beginner-friendly AI animation studio for Windows, built with Electron and a local Express server.

## Current features

- Dark desktop studio interface with Dashboard and module navigation
- AI Director: turns a story idea into an editable five-shot outline
- Text-to-video generation through Replicate's model API
- Optional first-frame image upload
- Character library with appearance and personality notes
- Scene builder with environment, lighting and camera notes
- Local project save/open/delete
- Timeline clip list and MP4 concatenation export using FFmpeg
- Media asset uploads stored locally
- Windows installer build configuration

## Requirements

- Windows 10/11 (64-bit)
- Node.js 20 or newer
- Internet connection for AI video generation
- A Replicate account and API token for paid video generation

## Run the app

1. Install Node.js from https://nodejs.org/.
2. Download this repository or clone it:
   `git clone https://github.com/42410/UI-Ultra-Instinct.git`
3. Open the project folder in Terminal / PowerShell.
4. Run `npm install`.
5. Copy `.env.example` to `.env`.
6. Add your private Replicate token to `.env` as `REPLICATE_API_TOKEN=r8_...`.
7. Run `npm start` to open the desktop studio.

You can also run `npm run web` and open http://127.0.0.1:4173 in a browser.

## Build a Windows installer

Run `npm install`, then `npm run dist`. The installer is written to the `release` folder.

## Important notes

- Never commit your `.env` file or share your API token.
- Replicate generation is not free; provider charges and model availability are controlled by Replicate.
- The AI Director currently creates a structured starter outline locally; it is not yet an LLM-powered scriptwriter.
- Character consistency controls, full manga panel parsing, lip-sync generation, multi-track audio editing, advanced transitions, and long-form rendering are planned next modules, not yet implemented.
- The timeline currently sequences generated clips; precise drag editing and audio tracks are not included in this first build.
- Video export requires generated clips to be downloadable and compatible with FFmpeg's concat demuxer.

## Project layout

- `electron/main.cjs` — desktop window and local server launcher
- `server.js` — local API, Replicate connection, project storage and export
- `public/index.html` — studio interface
- `public/app.css` — studio styling
- `public/app.js` — UI behavior and project workflows
