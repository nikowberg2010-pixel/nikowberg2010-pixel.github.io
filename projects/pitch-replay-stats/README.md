# Pitch Replay Stats

A local Python app for soccer video analysis. Upload a game clip, click the
four pitch corners, and get a 2D pitch replay with player and team stats.

## Run on Windows

1. Install Python 3.11 or newer from python.org. Tick **Add python.exe to PATH**.
2. Unzip this folder.
3. Double click `run_windows.bat`.
4. Your browser should open http://127.0.0.1:5000. If it does not, open that
   address yourself.
5. Keep the black terminal window open while you use the app. Close it to stop.

The first run downloads Flask, OpenCV and NumPy, so it takes longer than later runs.

## Run on Mac or Linux

```bash
bash run_mac_linux.sh
```

Then open http://127.0.0.1:5000.

## Use it

1. Click **Run demo** first to see how the dashboard works.
2. Upload a short game clip. A fixed wide camera works best.
3. Click the pitch corners in this order: top left, top right, bottom right,
   bottom left.
4. Click **Analyse video**.
5. Rename player tracks, tick **Me** for your track, turn on the heatmap, and
   tag events while watching the video.
6. Export the stats as CSV.

## Stats

Automatic estimates: player tracks, distance, top speed, average position,
thirds of the pitch, heatmap, team space control, team width and length,
defensive line height, and possession estimate when the ball is detected.

Manual tags: shots, goals, assists, passes, tackles, interceptions, fouls and
corners. These are tagged by you because a normal clip cannot prove them
automatically.

## Limits

Panning, zooming, players crossing, similar jersey colours and players leaving
the frame can split tracks or mix teams. Treat the numbers as estimates and
check them against the video. Do not claim a stat on a resume unless you can
explain how the app calculated it.
