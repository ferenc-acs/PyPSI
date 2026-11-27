# `pypsi` Package Layout

- `pypsi._core_rs`: Compiled Rust (`PyO3`) extension (`rust/src/{graph,percept,search,lib}.rs`).
- `pypsi.reality`: Parsers (`loader.py`), `.bmp` sprite/contour compositor (`bitmaps.py`), and stateful island labyrinth simulation (`world.py`).
- `pypsi.engine`: 7-motive & 29-station motivational regulator (`motivation.py`), 14-muscle Bézier face & sagittal EEG mapper (`face_eeg.py`), and Rasmussen behavioral loop (`session.py`).
- `pypsi.web`: FastAPI + WebSocket backend (`app.py`) and zero-Node Vanilla ES + HTML5 Canvas frontend (`static/`).
