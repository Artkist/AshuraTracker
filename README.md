# AshuraTracker
Track new release, pick ups in ashura its less a hassle 


A personal manga/manhwa chapter tracker.

## Features

- Add series
- Log chapter releases
- Search series and chapters
- Read/unread tracking
- SQLite database
- Duplicate prevention
- Dashboard

## Installation

Install Python 3.10 or newer.

Run:

pip install -r requirements.txt

Then:

uvicorn app:app --reload

Open this in your browser:

http://127.0.0.1:8000

## Database

Your series and chapters are saved locally in ashura.db.