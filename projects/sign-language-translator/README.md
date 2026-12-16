# Sign Language Translator v1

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

## Train your own model

The rule based classifier is the starter. To make it yours:

```
pip install opencv-python mediapipe scikit-learn numpy
python collect_samples.py A
python collect_samples.py B
python train_model.py samples.csv random_forest
```

Collect at least 50 samples per label at different angles and lighting. `train_model.py` reports test accuracy and saves `model.pkl`. KNN is also supported: `python train_model.py samples.csv knn`.

## Honest limits

J and Z need motion and are hard. A, S, and T look similar, and so do M and N. Full sign language also uses face, body, location, and context, and real translation needs a large training dataset. Confidence is a heuristic score, not a guarantee.

## Tests

`node test_classifier.js` checks synthetic landmark poses for A, B, C, L, V, W, Y, and I love you, plus smoothing and a mocked upload frame loop.

## Air Writing mode

Second tab in the app and portfolio demo. Point your index finger at the camera to put the pen down, draw capital letters in the air left to right with gaps between letters, and open your hand or make a fist to lift the pen. Pinching thumb to index also draws. Mouse and touch drawing work without a camera. Clear and undo stroke are built in.

Recognition renders strokes, segments letters by horizontal gaps, normalizes each letter, and template matches against capital A to Z templates by chamfer distance. It shows top 3 guesses with confidence per letter, builds the word, suggests a dictionary correction, and can speak the word.

Limits: capital letters only, one word at a time, clear gaps needed. Similar shapes like O and Q or I and T can confuse it. Template matching, not a trained neural network.

Test: `node test_airwriting.js` checks synthetic H, I, L, O, A, T, E, word segmentation, and dictionary suggestion.
