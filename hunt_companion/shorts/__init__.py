"""Shorts: from NVIDIA clips (or marks on a full-match recording) to a finished vertical Short.

The modules follow the pipeline: clips -> align -> merge -> cuts -> voices -> music -> render;
cli drives it. This package exports what the app, the watcher and the tools use.
"""
from hunt_companion.ffmpeg import FFMPEG, FFPROBE, NOWIN, probe_duration, run
from hunt_companion.shorts.clips import NAME_RE, OVERLAP_GAP, REC_DIR, Clip, Group, Recording, clip_from_name, group_clips, load_events, load_recordings, mark_deaths, with_marks
from hunt_companion.shorts.align import OBS_MIN_CORR, audio_mono, find_offset, lowpass, mix_gain, obs_offset, rec_audio
from hunt_companion.shorts.music import MUSIC_EXT
from hunt_companion.shorts.render import LAYOUTS
from hunt_companion.shorts.voices import audio_source

__all__ = [
    "FFMPEG",
    "FFPROBE",
    "NOWIN",
    "probe_duration",
    "run",
    "NAME_RE",
    "OVERLAP_GAP",
    "REC_DIR",
    "Clip",
    "Group",
    "Recording",
    "clip_from_name",
    "group_clips",
    "load_events",
    "load_recordings",
    "mark_deaths",
    "with_marks",
    "OBS_MIN_CORR",
    "audio_mono",
    "find_offset",
    "lowpass",
    "mix_gain",
    "obs_offset",
    "rec_audio",
    "MUSIC_EXT",
    "LAYOUTS",
    "audio_source",
]
