#!/usr/bin/env python3
import argparse
import math
import os
import subprocess
import sys
import uuid

from google.cloud import speech, storage


def get_duration(path: str) -> float:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True, check=True,
    )
    return float(result.stdout.strip())


def split_mp3(mp3_path: str, chunk_dir: str, chunk_seconds: int = 240) -> list[str]:
    duration = get_duration(mp3_path)
    num_chunks = math.ceil(duration / chunk_seconds)
    os.makedirs(chunk_dir, exist_ok=True)

    chunk_paths = []
    for i in range(num_chunks):
        start = i * chunk_seconds
        chunk_path = os.path.join(chunk_dir, f"chunk_{i:04d}.mp3")
        subprocess.run(
            ["ffmpeg", "-y", "-i", mp3_path, "-ss", str(start),
             "-t", str(chunk_seconds), "-c:a", "libmp3lame", "-q:a", "2", chunk_path],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        chunk_paths.append(chunk_path)
    return chunk_paths


def upload_to_gcs(local_path: str, bucket_name: str) -> str:
    client = storage.Client()
    bucket = client.bucket(bucket_name)
    blob_name = f"speech-to-text/{uuid.uuid4().hex}/{os.path.basename(local_path)}"
    blob = bucket.blob(blob_name)
    blob.upload_from_filename(local_path)
    uri = f"gs://{bucket_name}/{blob_name}"
    print(f"  Uploaded {os.path.basename(local_path)}")
    return uri


def delete_from_gcs(gcs_uri: str, bucket_name: str):
    client = storage.Client()
    bucket = client.bucket(bucket_name)
    prefix = gcs_uri.replace(f"gs://{bucket_name}/", "")
    for blob in bucket.list_blobs(prefix=prefix):
        blob.delete()


def transcribe_uri(client: speech.SpeechClient, gcs_uri: str, language: str) -> str:
    audio = speech.RecognitionAudio(uri=gcs_uri)
    config = speech.RecognitionConfig(
        encoding=speech.RecognitionConfig.AudioEncoding.MP3,
        language_code=language,
        enable_automatic_punctuation=True,
        model="video",
    )

    operation = client.long_running_recognize(config=config, audio=audio)
    response = operation.result(timeout=600)

    lines = []
    for result in response.results:
        lines.append(result.alternatives[0].transcript)
    return "\n".join(lines)


def transcribe_gcs_uri(gcs_uri: str, output_path: str, language: str, proxy: str | None = None):
    """Transcribe a single GCS URI directly."""
    if proxy:
        os.environ["HTTPS_PROXY"] = proxy
        os.environ["https_proxy"] = proxy

    client = speech.SpeechClient()
    print(f"Transcribing {gcs_uri}...")
    text = transcribe_uri(client, gcs_uri, language)

    with open(output_path, "w", encoding="utf-8") as f:
        f.write(text)

    print(f"Saved to {output_path}")
    return text


def transcribe_local(mp3_path: str, output_path: str, language: str,
                     bucket_name: str, proxy: str | None = None):
    """Split local MP3, upload each chunk to GCS, transcribe via URI."""
    if proxy:
        os.environ["HTTPS_PROXY"] = proxy
        os.environ["https_proxy"] = proxy

    client = speech.SpeechClient()

    duration = get_duration(mp3_path)
    file_size = os.path.getsize(mp3_path)
    print(f"Duration: {duration:.0f}s, Size: {file_size / 1024 / 1024:.1f}MB")

    # Split into chunks
    chunk_dir = mp3_path + "_chunks"
    chunk_paths = split_mp3(mp3_path, chunk_dir)
    print(f"Split into {len(chunk_paths)} chunks")

    try:
        results = []
        for i, cp in enumerate(chunk_paths):
            chunk_dur = get_duration(cp)
            chunk_size = os.path.getsize(cp) / 1024 / 1024
            print(f"\nChunk {i + 1}/{len(chunk_paths)} ({chunk_dur:.0f}s, {chunk_size:.1f}MB)")

            gcs_uri = upload_to_gcs(cp, bucket_name)
            try:
                results.append(transcribe_uri(client, gcs_uri, language))
            finally:
                delete_from_gcs(gcs_uri, bucket_name)

        text = "\n".join(results)

        with open(output_path, "w", encoding="utf-8") as f:
            f.write(text)

        print(f"\nSaved to {output_path}")
        return text
    finally:
        import shutil
        if os.path.exists(chunk_dir):
            shutil.rmtree(chunk_dir)


def main():
    parser = argparse.ArgumentParser(description="Transcribe MP3 to text via Google Speech-to-Text")
    parser.add_argument("input", help="Input: local MP3 file or GCS URI (gs://bucket/file.mp3)")
    parser.add_argument("output", nargs="?", help="Output TXT file (default: same name as input)")
    parser.add_argument("--proxy", default=os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy"),
                        help="Proxy URL, e.g. http://127.0.0.1:7890")
    parser.add_argument("--lang", default="en-US", help="Language code (default: en-US)")
    parser.add_argument("--bucket", default=os.environ.get("GCS_BUCKET", "the-middle"),
                        help="GCS bucket for upload (default: the-middle)")
    args = parser.parse_args()

    inp = args.input
    proxy = args.proxy

    if proxy:
        print(f"Using proxy: {proxy}")

    # GCS URI mode
    if inp.startswith("gs://"):
        output_path = args.output or inp.split("/")[-1].rsplit(".", 1)[0] + ".txt"
        text = transcribe_gcs_uri(inp, output_path, language=args.lang, proxy=proxy)
        print("\n--- Result ---")
        print(text)
        return

    # Local file mode
    mp3_path = inp
    output_path = args.output or os.path.splitext(mp3_path)[0] + ".txt"
    text = transcribe_local(mp3_path, output_path, language=args.lang,
                            bucket_name=args.bucket, proxy=proxy)
    print("\n--- Result ---")
    print(text)


if __name__ == "__main__":
    main()
