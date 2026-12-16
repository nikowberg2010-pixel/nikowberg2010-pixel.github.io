Pitch Replay Stats v3: full match fast mode

What changed:
- Videos over 10 minutes switch to fast mode automatically.
- A 40 minute match is sampled at 2 frames per second instead of analysing
  every frame at full resolution.
- Frames are resized to at most 960 pixels wide for detection.
- Skipped frames are grabbed without full colour decoding.
- Players are detected against a median background built across the match.
- You now get a progress bar, sampled frame count, time estimate and a
  cancel button.
- Only active player tracks are matched, so long matches do not slow down as
  thousands of old tracks pile up.

How to upgrade without re-uploading your 40 minute video:
1. Close the old black Pitch Replay terminal window.
2. Copy app.py from this v3 folder into your existing pitch-replay-app folder.
   Replace the old app.py when Windows asks.
3. Double click run_windows.bat in that existing folder.
4. Refresh http://127.0.0.1:5000.
5. Your uploaded video is still in the uploads folder, but the page needs you
   to choose it again with Upload video, then click the four corners and press
   Analyse video. Choosing it again copies it locally, it does not send it
   anywhere online.

Expected time for a 40 minute match depends on your computer and video
resolution. The progress bar will show an estimate after the first samples.
Keep the terminal open until it reaches 100 percent.
