.PHONY: build-sandbox up down backend-dev frontend-dev test clean

build-sandbox:
	docker build -t coding-harness-sandbox:latest ./sandbox

up: build-sandbox
	docker compose up --build

down:
	docker compose down

backend-dev:
	cd backend && uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

frontend-dev:
	cd frontend && npm run dev

test:
	cd backend && python3 -m unittest discover -s tests -v

clean:
	rm -rf .harness_cache .harness_workspaces .harness_data
