"""Entry point: a console program for now. The app window comes later."""

import time
from queue import SimpleQueue

from rodnoy import __version__, paths
from rodnoy.language_guard import LanguageGuard
from rodnoy.listener import Listener, Utterance
from rodnoy.mediamtx import SOURCE_PATH, MediaMtx, local_address
from rodnoy.recognise import Recogniser
from rodnoy.settings import load_settings
from rodnoy.source import SourceReader
from rodnoy.terms import TermList
from rodnoy.terms_file import load_terms
from rodnoy.translate import TranslationError, Translator

TARGET_LANGUAGE = "ru"


def main() -> None:
    settings = load_settings(paths.SETTINGS)
    terms = load_terms(paths.TERMS)
    print(f"rodnoy {__version__}: loading the models…", flush=True)
    translator = Translator(
        settings.ollama_url, settings.ollama_model, settings.source_language, TARGET_LANGUAGE
    )
    translator.load()
    recogniser = Recogniser(paths.WHISPER)
    mediamtx = MediaMtx(paths.MEDIAMTX, paths.HOME, settings.srt_port)
    utterances: SimpleQueue[Utterance] = SimpleQueue()
    listener = Listener(
        SourceReader(paths.FFMPEG, mediamtx.url("read", SOURCE_PATH)),
        recogniser,
        LanguageGuard(settings.source_language, settings.translate_others),
        lambda: terms,
        utterances.put,
    )
    print(
        "Send the Source to "
        f"srt://{local_address()}:{settings.srt_port}?streamid=publish:{SOURCE_PATH}",
        flush=True,
    )
    try:
        while True:
            _translate(utterances.get(), translator, terms)
    except KeyboardInterrupt:
        pass
    finally:
        listener.close()
        mediamtx.close()


def _translate(utterance: Utterance, translator: Translator, terms: TermList) -> None:
    started = time.monotonic()
    try:
        translation = translator.translate(utterance.text, terms, utterance.language)
    except TranslationError as error:
        translation = f"[{error}]"
    now = time.monotonic()
    print(
        f"\n{utterance.text}\n{translation}\n"
        f"  pause {utterance.cut_seconds:.2f} s, Whisper {utterance.recognise_seconds:.2f} s, "
        f"translation {now - started:.2f} s, total {now - utterance.ended_at:.2f} s",
        flush=True,
    )


if __name__ == "__main__":
    main()
