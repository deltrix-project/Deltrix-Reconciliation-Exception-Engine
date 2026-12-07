# Week 1 task cards (each task is 3 hours or less; done = runs on another laptop)
Everyone: install JDK 17, Maven, Node 20, Python 3.11, Docker, Git; confirm each prints a version.
ML person:  cd ml; python -m venv .venv; activate it; pip install -r requirements.txt; python generate.py; python reference_matcher.py
Backend:    create a project at start.spring.io (Web, Validation, MySQL Driver, Actuator); add backend/starter/ImportController.java; run it
Database:   copy .env.example to .env; docker compose up -d; connect with MySQL Workbench; write the first table by hand
Frontend:   npm create vite@latest frontend -- --template react; add frontend/starter/Upload.jsx; show it on screen
Gate: a CSV uploaded from the React page reaches Spring Boot and returns the row count.
