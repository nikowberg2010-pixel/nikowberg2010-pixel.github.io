Pitch Replay v10
Fix: annotated video download reliability

What was wrong
The old button rendered the video and tried a browser blob download.
Large renders could fail silently, and mp4v video often will not preview in Chrome.

What v10 does
1. Renders the annotated video and saves the MP4 in the app output folder.
2. Shows the annotated video in an in page preview player.
3. Shows a direct Download annotated MP4 link.
4. Shows file size, frame count, duration, and saved location.
5. Shows a clear error message in the page if the render fails.
6. Tries H.264 first. If OpenCV falls back to mp4v and ffmpeg is available,
   it transcodes to H.264 with faststart so Chrome can preview it.
7. Default render is capped at the analysed first 2 minutes.

Install, exact steps
1. Close the old black Pitch Replay window.
2. Unzip pitch-replay-app-v10.zip.
3. Copy only app.py from the v10 folder into your existing pitch-replay-app folder.
4. Replace the old app.py when Windows asks.
5. Double click run_windows.bat in your existing pitch-replay-app folder.
6. Wait for the browser to open, or refresh http://127.0.0.1:5000
7. Upload your video, click 6 to 8 spread out visible landmarks, analyse First 2 minutes.
8. Click Create annotated video. Keep the tab open while it renders.
9. Watch the preview player that appears, or click Download annotated MP4.
10. If download still fails, open the output folder inside pitch-replay-app.
    The MP4 is saved there as pitch-replay-annotated-xxxxxxxx.mp4.

Notes
Track numbers are computer track IDs, not jersey shirt numbers.
Jersey numbers are manual entry only.
Speed is an estimate and depends on landmark calibration.
