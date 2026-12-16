# Sign Language Translator

Translates ASL fingerspelling A to Z, plus hello, thank you, please, yes, no, and I love you, into English text and speech. This is not full ASL grammar.

## Run

Windows: double click `run_windows.bat`, then open http://127.0.0.1:5008

Mac or Linux: `./run_mac_linux.sh`, then open http://127.0.0.1:5008

## How it works

1. MediaPipe Hands, a pretrained landmark detector, finds 21 landmarks per hand in the browser. Video never leaves your device.
2. Landmarks are normalized relative to the wrist and hand scale.
3. Original classifier logic in `static/classifier.js` measures finger extension, curl angles, thumb position, spread, and pinch, then scores the sign with a confidence value.
4. Wrist motion over recent frames helps with J, Z, wave hello, yes, please, and thank you.
5. Smoothing and debounce mean a sign must be held steady before it is added to the sentence. Space, delete, speak, and transcript download are built in.

Inputs: live webcam, with browser camera permission, or an uploaded video file processed frame by frame. Works best with one hand facing the camera, good light, plain background.

MediaPipe loads from a CDN, so first run needs internet. If the CDN cannot load, the page says so and the offline demo pose buttons still test the classifier.

## Train your own model, and use it live

Training now improves the local app. The static portfolio demo always uses the rule classifier, because a web page cannot load your `model.pkl`. The local app can.

Easiest Windows path:

1. Double click `train_windows.bat`. It installs the training tools.
2. Type a label like `A`, hold that sign in front of the webcam, press SPACE many times from different angles and lighting, press Q.
3. Repeat for each label, at least 50 samples per label. Type `DONE` when finished.
4. It trains and saves `model.pkl` in this folder.
5. Double click `run_windows.bat`, open http://127.0.0.1:5008, tick **Use my trained model**.
6. Hold signs. The app sends normalized hand landmarks to the local `/api/predict_landmarks` endpoint about 6 times per second and shows your model label, confidence, and top 3 guesses. If no model exists, it says so clearly and falls back to the rule classifier.

Manual path:

```
pip install opencv-python mediapipe scikit-learn numpy
python collect_samples.py A
python collect_samples.py B
python train_model.py samples.csv random_forest
```

`train_model.py` reports test accuracy and saves `model.pkl`. Retrain any time after collecting more samples. The running app reloads `model.pkl` automatically when the file changes, no restart needed. KNN is also supported: `python train_model.py samples.csv knn`.

Tips that actually help accuracy: collect samples in the same lighting and camera position you will use live, vary angle and distance a little, include confusable pairs like A, S, T and M, N, and keep labels consistent. A model trained only on A and B can only ever answer A or B.

## Honest limits

J and Z need motion and are hard. A, S, and T look similar, and so do M and N. Full sign language also uses face, body, location, and context, and real translation needs a large training dataset. Confidence is a heuristic score, not a guarantee.

## Tests

`node test_classifier.js` checks synthetic landmark poses for A, B, C, L, V, W, Y, and I love you, plus smoothing and a mocked upload frame loop.

## Air Writing mode

Second tab in the app and portfolio demo. Point your index finger at the camera to put the pen down and draw capital letters left to right. Ball your hand into a fist to lift the pen and move to the next letter, then point again to resume. A big PEN DOWN green or PEN UP red badge shows the state, and a ring marks your fingertip. Fist detection checks all four fingers for curl, the first fist frame freezes drawing, and losing the hand lifts the pen. Landmarks are mapped through the object-fit cover crop, so the trail aligns with your finger even when the webcam aspect ratio differs from the stage. Mouse and touch drawing work without a camera. Clear and undo stroke are built in. Mirror selfie view is on by default so letters read left to right as you draw them facing the camera. Turn it off for uploaded videos that are not mirrored.

Recognition renders strokes, segments letters by horizontal gaps, normalizes each letter, and template matches against capital A to Z templates by chamfer distance. It shows top 3 guesses with confidence per letter, builds the word, suggests a dictionary correction, and can speak the word.

Limits: capital letters only, one word at a time, clear gaps needed. Similar shapes like O and Q or I and T can confuse it. Template matching, not a trained neural network.

Test: `node test_airwriting.js` checks synthetic H, I, L, O, A, T, E, word segmentation, dictionary suggestion, fist versus point gesture, pen hysteresis, cover crop mapping, and smoothing lag.
