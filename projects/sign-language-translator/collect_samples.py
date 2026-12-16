"""Collect your own hand landmark samples for training.

Usage: python collect_samples.py A
Hold the sign in front of the webcam. Press SPACE to save a sample, Q to quit.
Saves normalized landmarks (21 points x,y,z relative to wrist, scaled) to samples.csv.
Needs: pip install opencv-python mediapipe
"""
import csv
import os
import sys

LABEL = (sys.argv[1] if len(sys.argv) > 1 else "A").upper()
OUT = "samples.csv"


def normalize(lm):
    wrist = lm[0]
    scale = ((lm[9].x - wrist.x) ** 2 + (lm[9].y - wrist.y) ** 2) ** 0.5 or 1.0
    row = []
    for p in lm:
        row += [(p.x - wrist.x) / scale, (p.y - wrist.y) / scale, (p.z - wrist.z) / scale]
    return row


def main():
    import cv2
    import mediapipe as mp

    hands = mp.solutions.hands.Hands(max_num_hands=1, min_detection_confidence=0.6)
    draw = mp.solutions.drawing_utils
    cap = cv2.VideoCapture(0)
    saved = 0
    new_file = not os.path.exists(OUT)
    with open(OUT, "a", newline="") as f:
        writer = csv.writer(f)
        if new_file:
            writer.writerow(["label"] + [f"f{i}" for i in range(63)])
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            frame = cv2.flip(frame, 1)
            res = hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
            lm = res.multi_hand_landmarks[0].landmark if res.multi_hand_landmarks else None
            if lm:
                draw.draw_landmarks(frame, res.multi_hand_landmarks[0],
                                    mp.solutions.hands.HAND_CONNECTIONS)
            cv2.putText(frame, f"Label {LABEL}  saved {saved}  SPACE save  Q quit",
                        (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
            cv2.imshow("Collect samples", frame)
            key = cv2.waitKey(1) & 0xFF
            if key == ord("q"):
                break
            if key == 32 and lm:
                writer.writerow([LABEL] + normalize(lm))
                saved += 1
    cap.release()
    cv2.destroyAllWindows()
    print(f"Saved {saved} samples for {LABEL} to {OUT}")


if __name__ == "__main__":
    main()
