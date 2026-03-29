# MP3 to Text (Google Speech-to-Text)

Convert MP3 audio files to text using Google Cloud Speech-to-Text API.

## Setup

1. Create a Google Cloud project with Speech-to-Text API enabled
2. Create a service account and download the JSON key
3. Create a GCS bucket and grant the service account **Storage Object Admin** role
4. Set environment variables:

```bash
export GOOGLE_APPLICATION_CREDENTIALS="/path/to/your-key.json"
```

5. Install dependencies:

```bash
uv sync
```

## Usage

**From GCS URI:**

```bash
uv run transcribe.py gs://your-bucket/audio.mp3 --proxy http://127.0.0.1:7890
```

**From local file (auto-uploads to GCS, then deletes):**

```bash
uv run transcribe.py audio.mp3 --bucket your-bucket --proxy http://127.0.0.1:7890
```

**Options:**

| Flag | Default | Description |
|------|---------|-------------|
| `--proxy` | `HTTPS_PROXY` env | Proxy URL |
| `--lang` | `en-US` | Language code |
| `--bucket` | `GCS_BUCKET` or `the-middle` | GCS bucket for local uploads |
