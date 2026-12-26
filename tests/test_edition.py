import pytest

import edition as ed
from edition import LITE, PRO, Job, check_job


def job(**kw):
    base = dict(input_path="rec.webm", do_video=True, do_audio=True, do_transcript=True,
                audio_mode="aac_hq", model_size="base", device="cpu", language="English")
    base.update(kw)
    return Job(**base)


def test_lite_basic_job_is_allowed():
    assert check_job(job(), LITE).ok


def test_lite_transcript_only_is_allowed():
    assert check_job(job(do_video=False, do_audio=False), LITE).ok


def test_lite_tiny_model_allowed():
    assert check_job(job(model_size="tiny"), LITE).ok


@pytest.mark.parametrize("kw,feature", [
    (dict(audio_mode="flac"), "audio_mode"),
    (dict(audio_mode="copy"), "audio_mode"),
    (dict(do_video=False), "split"),
    (dict(do_audio=False), "split"),
    (dict(model_size="small"), "model"),
    (dict(model_size="large-v3"), "model"),
    (dict(device="auto"), "device"),
    (dict(device="npu"), "device"),
    (dict(device="nvidia-gpu"), "device"),
    (dict(language="Auto-detect"), "language"),
    (dict(language="Bahasa Indonesia"), "language"),
])
def test_lite_locks_pro_features(kw, feature):
    c = check_job(job(**kw), LITE)
    assert feature in c.locked and not c.ok
    assert "Pro" in c.message(LITE)


def test_lite_silent_webm_is_not_a_split():
    # No audio track in the source: video-only output is just what the file has.
    assert check_job(job(do_audio=False, has_audio=False), LITE).ok


def test_lite_audio_settings_ignored_when_not_encoding_audio():
    assert check_job(job(do_video=False, do_audio=False, do_transcript=True, audio_mode="flac"), LITE).ok


def test_lite_transcript_settings_ignored_when_no_transcript():
    assert check_job(job(do_transcript=False, model_size="large-v3", device="npu", language="Spanish"), LITE).ok


@pytest.mark.parametrize("ext", ed.input_extensions())
def test_lite_opens_every_file_type(ext):
    audio_only = ext in ed.INPUT_AUDIO_EXTENSIONS
    assert check_job(job(input_path="FILE" + ext.upper(), do_video=not audio_only, has_video=not audio_only), LITE).ok


@pytest.mark.parametrize("kw", [dict(input_path="a.mkv"), dict(audio_mode="flac"), dict(do_video=False),
                                dict(model_size="large-v2"), dict(device="intel-gpu"), dict(language="Spanish")])
def test_pro_allows_everything(kw):
    assert check_job(job(**kw), PRO).ok


def test_lists_match_original_app():
    # The full lists equal what TranPose Studio 1.0 offered.
    assert ed.ALL_MODEL_SIZES == ["tiny", "base", "small", "medium", "large-v2", "large-v3"]
    assert ed.ALL_DEVICES == ["auto", "npu", "intel-gpu", "nvidia-gpu", "cpu"]
    assert ed.ALL_AUDIO_MODES == ["aac_hq", "flac", "copy"]
    assert ed.model_sizes(PRO) == ed.ALL_MODEL_SIZES and ed.model_sizes(LITE) == ["tiny", "base"]
    assert ed.devices(LITE) == ["cpu"] and ed.default_device(LITE) == "cpu" and ed.default_device(PRO) == "auto"


def test_input_list_covers_original_browse_filter():
    original = ("*.webm *.mp4 *.mkv *.mov *.avi *.flv *.wmv *.m4v *.ts "
                "*.mp3 *.wav *.m4a *.aac *.flac *.ogg *.opus *.wma").split()
    exts = set(ed.input_extensions())
    for pat in original:
        assert pat[1:] in exts


def test_lock_labels_round_trip():
    lab = ed.label_for("small", ed.model_sizes(LITE))
    assert ed.is_locked_label(lab) and ed.value_from_label(lab) == "small"
    assert ed.label_for("base", ed.model_sizes(LITE)) == "base"
    assert ed.value_from_label("base") == "base"


def test_names():
    assert ed.app_name(LITE) == "TranPose Studio Lite" and ed.app_name(PRO) == "TranPose Studio Pro"


def test_language_constant_matches_transcriber():
    import transcriber
    assert ed.AUTO_DETECT_LANGUAGE in transcriber.LANGUAGES
    assert transcriber.LANGUAGES[ed.AUTO_DETECT_LANGUAGE] is None
    assert transcriber.LANGUAGES[ed.LITE_LANGUAGE] == "en"
