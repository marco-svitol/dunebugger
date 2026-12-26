import os
import random
import vlc
import time

# import supervisor.InTime as InTime
# from datetime import datetime
from os import path
import atexit

from dunebugger_settings import settings
from dunebugger_logging import logger


class AudioPlayer:
    def __init__(self):
        self.musicVolume = settings.normalMusicVolume
        self.sfxVolume = settings.normalSfxVolume
        self.eastereggTriggered = False
        self.vlcdevice = settings.vlcdevice
        self.audio_available = True

        try:
            # Try to initialize VLC with ALSA audio output
            vlc_args = []
            if self.vlcdevice:
                vlc_args.append(self.vlcdevice)
            
            self.vlcinstance = vlc.Instance(vlc_args)
            self.musiclistplayer = self.vlcinstance.media_list_player_new()
            self.sfxplayer = self.vlcinstance.media_player_new()
            self.musicplayer = self.vlcinstance.media_player_new()
            
            logger.info("Audio system initialized successfully")
        except Exception as e:
            logger.warning(f"Audio initialization failed: {e}")
            logger.warning("Running in audio-disabled mode")
            self.audio_available = False
            # Initialize dummy objects to prevent crashes
            self.vlcinstance = None
            self.musiclistplayer = None
            self.sfxplayer = None
            self.musicplayer = None

        atexit.register(self.vstopaudio)

    def set_music_volume(self, volume):
        if 0 <= volume <= 100:
            self.musicVolume = volume
            self.musicSetVolume(volume)
        else:
            raise ValueError(f"Invalid music volume level: {volume}. Must be between 0-100.")

    def get_music_volume(self):
        return self.musicVolume

    def get_sfx_volume(self):
        return self.sfxVolume

    def set_sfx_volume(self, volume):
        if 0 <= volume <= 100:
            self.sfxVolume = volume
            self.sfxSetVolume(volume)
        else:
            logger.warning(f"Invalid SFX volume level: {volume}. Must be between 0-100.")

    def get_music_path(self, music_folder):
        return path.join(path.dirname(path.abspath(__file__)), "/opt/dunebugger-data/music", music_folder)

    def get_sfx_filepath(self, sfx_file):
        return path.join(path.dirname(path.abspath(__file__)), "/opt/dunebugger-data/sfx", sfx_file)

    def checkaudioext(self, filename):
        audioext = [
            "AAC",
            "AC3",
            "AIFF",
            "AMR",
            "AU",
            "FLAC",
            "M4A",
            "MIDI",
            "MKA",
            "MP3",
            "OGA",
            "RA",
            "VOC",
            "WAV",
            "WMA",
        ]
        if filename[-3:].upper() in audioext:
            return True
        return False

    def playMusic(self, music_folder):
        if not self.audio_available:
            logger.debug("Audio not available - skipping music playback")
            return
        music_files = self.get_music_files(music_folder)
        self.set_music_volume(settings.normalMusicVolume)
        self.vplaymusic(music_files)

    def play_sfx(self, sfx_file):
        if not self.audio_available:
            logger.debug("Audio not available - skipping SFX playback")
            return
        self.vplaysfx(sfx_file)

    def get_music_files(self, music_folder, max_files=20):
        music_files = [os.path.join(music_folder, f) for f in os.listdir(music_folder)]  # get complete file paths
        # Filter to keep only valid audio files
        music_files = [f for f in music_files if self.checkaudioext(f)]
        logger.info(f"Added {str(len(music_files))} music files from folder {music_folder}")

        random.shuffle(music_files)  # shuffle list

        if len(music_files) > max_files:
            music_files = music_files[:max_files-1]  # get only the first max_files songs

        if settings.eastereggEnabled and self.eastereggTriggered:
            logger.info("EasterEgg enabled!!")
            easter_egg_folder = self.get_music_path("easteregg")
            easter_egg_files = [os.path.join(easter_egg_folder, f) for f in os.listdir(easter_egg_folder)]  # get complete file paths
            # Filter easter egg files to only include valid audio files
            easter_egg_files = [f for f in easter_egg_files if self.checkaudioext(f)]
            # Add easter egg files at the beginning of the music files list
            music_files = easter_egg_files + music_files
            self.eastereggTriggered = False

        return music_files

    def vplaymusic(self, music_files):
        if not self.audio_available:
            logger.debug("Audio not available - skipping music playback")
            return

        # self.setVolumeBasedOntime()

        playlist = self.vlcinstance.media_list_new()
        for song in range(len(music_files)):
            playlist.add_media(self.vlcinstance.media_new(music_files[song]))

        self.musiclistplayer.set_media_list(playlist)

        self.musiclistplayer.set_playback_mode(vlc.PlaybackMode.loop)
        self.musiclistplayer.play()

        self.musicplayer = self.musiclistplayer.get_media_player()
        time.sleep(0.1)
        logger.info("Setting music volume at " + str(self.musicVolume))

        logger.info("Playing music (first three songs): " + music_files[0] + " " + music_files[1] + " " + music_files[2])

        self.musicSetVolume(self.musicVolume)

    def vplaysfx(self, sfx_file):
        if not self.audio_available:
            logger.debug("Audio not available - skipping SFX playback")
            return
            
        media = self.vlcinstance.media_new(sfx_file)

        self.sfxplayer.set_media(media)
        self.sfxSetVolume(self.sfxVolume)

        self.sfxplayer.play()
        logger.info(f"Playing sfx : {sfx_file}")

    def vstopaudio(self, fadeout_secs=3):
        try:
            if self.audio_available and (self.musicVolume > 0 or self.sfxVolume > 0):
                if self.musicVolume > self.sfxVolume:  # calculate pause interval. Takes higher volume
                    fadeoutpause = int(fadeout_secs) / (self.musicVolume * 1.0)
                else:
                    fadeoutpause = int(fadeout_secs) / (self.sfxVolume * 1.0)

                logger.info("Fading out in " + str(fadeout_secs) + " seconds")

                mvol = self.musicVolume
                svol = self.sfxVolume

                while mvol > 0 or svol > 0:
                    if self.musicplayer is not None and mvol > 0:
                        mvol -= 1
                        self.musicplayer.audio_set_volume(mvol)
                    if self.sfxplayer is not None and svol > 0:
                        svol -= 1
                        self.sfxplayer.audio_set_volume(svol)
                    print(".", end="", flush=True)
                    time.sleep(fadeoutpause)
                print("\n")
                self.musiclistplayer.stop()
                self.sfxplayer.stop()
        except Exception as e:
            logger.warning(f"vstopaudio exception: {e}")
            return

    def musicSetVolume(self, vol):
        if not self.audio_available or not self.musicplayer:
            logger.debug("Audio not available - skipping music volume set")
            return
        self.musicplayer.audio_set_volume(vol)
        logger.info("Setting music volume at " + str(vol))

    def sfxSetVolume(self, vol):
        if not self.audio_available or not self.sfxplayer:
            logger.debug("Audio not available - skipping SFX volume set")
            return
        self.sfxplayer.audio_set_volume(vol)
        logger.debug("Setting sfx volume at " + str(vol))

    # def setVolumeBasedOntime(self):
    #     # check current date against calendar delle messe per impostare volume
    #     self.musicVolume = self.normalMusicVolume
    #     self.sfxVolume = self.normalSfxVolume
    #     logger.debug("MusicVolume: " + str(self.musicVolume) + " SfxVolume: " + str(self.sfxVolume))
    #     if not self.ignoreQuietTime:
    #         if not isinstance(InTime.getNTPTime(), int):  # time not synced
    #             self.musicVolume = self.quietMusicVolume
    #             self.sfxVolume = self.quietSfxVol
    #             logger.info("Orario non sincronizzato: vol musica=" + str(self.musicVolume) + " vol sfx=" + str(self.sfxVolume))
    #         elif InTime.duranteCelebrazioni(datetime.now(), 372):
    #             self.musicVolume = self.quietMusicVolume
    #             self.sfxVolume = self.quietSfxVol
    #             logger.info("Siamo durante una celebrazione: vol music=" + str(self.musicVolume) + " vol sfx=" + str(self.sfxVolume))

    def setEasterEggTrigger(self, easter_egg_trigger):
        self.eastereggTriggered = easter_egg_trigger
