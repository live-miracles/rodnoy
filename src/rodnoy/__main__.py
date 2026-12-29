"""Entry point: a console program for now. The app window comes later."""

from threading import Event

from rodnoy import __version__, paths
from rodnoy.dub import DubEvent, Skipped, Spoken, Translated
from rodnoy.engine import Engine
from rodnoy.mediamtx import SOURCE_PATH, local_address
from rodnoy.settings import load_settings
from rodnoy.terms_file import load_terms

TARGET_LANGUAGE = "ru"
VOICE = "ru_RU-dmitri-medium"


def main() -> None:
    settings = load_settings(paths.SETTINGS)
    terms = load_terms(paths.TERMS)
    print(f"rodnoy {__version__}: loading the models…", flush=True)
    stopped = Event()
    engine = Engine(lambda: terms, lambda _: None, _print_event)
    try:
        engine.start(TARGET_LANGUAGE, VOICE, settings)
        server = f"srt://{local_address()}:{settings.srt_port}?streamid="
        print(
            f"Send the Source to {server}publish:{SOURCE_PATH}\n"
            f"Read the Dub from {server}read:{TARGET_LANGUAGE}",
            flush=True,
        )
        # With a timeout, because Ctrl+C does not interrupt an endless wait on Windows.
        while not stopped.wait(1):
            pass
    except KeyboardInterrupt:
        pass
    finally:
        engine.close()


def _print_event(language: str, event: DubEvent) -> None:
    match event:
        case Translated(utterance, translation, translate_seconds, speak_seconds):
            line = (
                f"\n{utterance.text}\n{translation}\n"
                f"  pause {utterance.cut_seconds:.2f} s, "
                f"Whisper {utterance.recognise_seconds:.2f} s, "
                f"translation {translate_seconds:.2f} s, Voice {speak_seconds:.2f} s"
            )
        case Spoken(_, translation, delay):
            line = f"  {language} spoken {delay:.2f} s behind: {translation}"
        case Skipped(_, text, reason):
            line = f"  {language} skipped, {reason}: {text}"
    print(line, flush=True)


if __name__ == "__main__":
    main()
