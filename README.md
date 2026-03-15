# Spotify Jedi v4

Desktop application for controlling Spotify with hand gestures recognized from a webcam feed.

The app uses:
- `MediaPipe` for hand landmark detection
- a local `scikit-learn` gesture classifier
- `PySide6` + `OpenGL` for the desktop UI
- `Spotipy` for Spotify Web API control

## What It Does

The camera image is captured in real time, processed in a background thread, and turned into gesture events. Those events can trigger Spotify actions such as:
- next track
- previous track
- pause
- play
- volume up / volume down
- add current track to liked songs

The application also renders a live camera preview, HUD overlays, optional hand landmarks, deadzone visualization, MediaPipe mode info, and optional gesture debug panels.

## How It Works

High-level pipeline:
1. `CameraReader` captures frames from the selected webcam.
2. A processor thread runs `MediaPipe Hands` and extracts hand landmarks.
3. Landmarks are normalized and classified by the local ML model in `gesture_model/`.
4. The main UI thread renders the preview and reacts to recognized gestures.
5. Spotify commands are sent through a worker queue to avoid blocking the UI.

## Main Gestures

The current gesture labels expected by the app are:
- `fingers`
- `choke`
- `peace`
- `volume`
- `essa`

Behavior in the current code:
- `fingers`: next / previous track using horizontal deadzone movement
- `choke`: pause playback
- `peace`: resume playback
- `volume`: volume control by hand rotation
- `essa`: add current track to liked songs

The exact quality of recognition depends on the trained model files in `gesture_model/` and the training data in `gesture_data/` - those were made custom for this project.

## First-Time Setup

### 1. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 2. Create a Spotify developer app

Open the Spotify Developer Dashboard and create an application:
- https://developer.spotify.com/dashboard/

Add a redirect URI, for example:

```text
http://127.0.0.1:8888/callback
```

### 3. Configure environment variables

The application opens a configuration dialog on startup for first time configuration.
User data is stored in a local `.env` file in the project root with your own values.

Example .env configuration:

```env
SPOTIPY_CLIENT_ID=
SPOTIPY_CLIENT_SECRET=
SPOTIPY_REDIRECT_URI=
WIN_WIDTH=640
WIN_HEIGHT=360
DEFAULT_CAM=0
SHOW_FPS=True
SHOW_HAND_LANDMARKS=True
SHOW_WINDOW_DIMENSIONS=False
SHOW_MEDIAPIPE_MODE_DEBUG=True
SHOW_DEADZONE_RECT=True
MEDIAPIPE_MODEL_COMPLEXITY=1
ENABLE_MIDDLE_FINGER_SHUTDOWN=False
VOLUME_GESTURES_ENABLED=False
SHOW_ML_GESTURE_DEBUG=False
SHOW_HISTORY_PANEL=False
DRAWING_ENABLED=False
```

### 4. Run the app

From the project directory:

```bash
python jedi.py
```

## Runtime Controls

Keyboard shortcuts:
- `Esc`: close the app
- `L`: toggle FPS, landmarks, window dimensions, and MediaPipe mode display
- `D`: toggle deadzone rectangle
- `R`: reset pinky drawing path
- `H`: show or hide history panel
- `S`: arm or disarm middle-finger shutdown
- `P`: enable or disable pinky drawing
- `M`: toggle ML gesture debug
- `V`: enable or disable volume gestures
- `G`: switch MediaPipe model complexity between light and heavy

## Notes And Safety

- Do not commit your `.env` file. It contains Spotify credentials.
- `ENABLE_MIDDLE_FINGER_SHUTDOWN=True` can shut down the computer immediately. Keep it disabled unless you really want that behavior.
- This app depends on an active Spotify device and valid Spotify authorization.
- Webcam quality, lighting, GPU/driver behavior, and trained model quality strongly affect recognition accuracy.

## Repository Structure

Important files and folders:
- `jedi.py`: main application
- `jedi.bat`: Windows launcher
- `requirements.txt`: Python dependencies
- `gesture_model/`: trained classifier, scaler, and label encoder
- `gesture_data/`: training dataset

## Publishing This Repository

Before making the repo public:
1. Remove secrets from `.env` and keep `.env` untracked.
2. Verify that you have the right to publish everything in `gesture_data/` and `gesture_model/`.
3. Include the license for your own code.
4. Keep in mind that third-party packages keep their own licenses.
5. Review Spotify's developer policies before distributing the app to other users.

## Third-Party Software

This project depends on third-party libraries and services, including:
- `PySide6`
- `MediaPipe`
- `OpenCV`
- `NumPy`
- `scikit-learn`
- `Spotipy`
- `PyOpenGL`
- `python-dotenv`
- `psutil`
- `joblib`
- `colorama`
- `protobuf`

These components are not covered by the MIT license for this repository. Each retains its own license and terms.

Examples of important cases:
- `PySide6` is distributed under Qt licensing terms, including LGPL-related obligations.
- Spotify integration is subject to Spotify developer terms and policies.
- Model and dataset publication rights depend on the origin of the training data and model artifacts.

## Third-Party Services

This application uses Spotify Web API:
- https://developer.spotify.com/documentation/web-api
- https://developer.spotify.com/policy

If you share this project publicly, other users should provide their own Spotify application credentials unless you intentionally distribute access under your own developer setup.

## License

This repository can be licensed under MIT for the original source code in this project.

That MIT license applies only to the original code and files you have the right to license. It does not replace the licenses or terms of any third-party dependency, service, model, or dataset.

## Remarks 

After some optimizations regarding the image flip using shaders instead of opencv - volume control works the other way arround and due to lack of time I decided to just skip it anyway instead of fixing. 
Feel free to paste code into any AI for more explanations and learning. Be creative!