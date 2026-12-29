package ch.jellyplayer.tv;

/** What PlayerActivity needs from a player: ExoPlayer (default) or libVLC. Main thread only. */
interface Engine {
    interface Listener {
        void onPlaying();

        void onPaused();

        /** The tracks are known: audio and subtitles can be selected. */
        void onTracks();

        /** Buffering text, empty when done. */
        void onStatus(String text);

        void onEnded();

        void onFailed(String reason);
    }

    void open(double startSeconds);

    void play();

    void pause();

    boolean isPaused();

    /** Playing for real: neither paused nor buffering. */
    boolean isPlaying();

    long positionMs();

    long durationMs();

    void seekTo(long ms);

    /** 1 = normal. The voices keep their pitch. */
    void setSpeed(float speed);

    /** Selects the Jellyfin audio stream; false when it cannot be played. */
    boolean selectAudio(int index);

    /** Jellyfin index of the audio stream really playing, null if unknown. */
    Integer playingAudio();

    /** Selects the Jellyfin subtitle stream, null for none; false when not found. */
    boolean selectSubtitle(Integer index);

    /** Enough is downloaded to play: if nothing moves, the decoder is stuck, not the network. */
    boolean hasData();

    /** One line for the log. */
    String describe();

    /** Pictures shown so far, -1 if unknown. */
    int picturesShown();

    void release();
}
