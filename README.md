# FamilyTree Project

This project implements a **Family Tree web application** with clear separation of concerns.

## Folder Structure

- **Backend**: FastAPI-based backend
  - **Presentation**: API endpoints (controllers).
  - **Business**: Core business logic / services.
  - **Data**: Data access layer.
    - **Repositories**: Database operations.
    - **Models**: ORM models with SQLAlchemy.
    - **Migration**: Database migrations (Alembic).
  - **Shared**: Config, security, utilities, logging.
  - **Tests**: Unit and Integration tests.

- **Frontend**: React-based user interface
  - **Components**: Reusable UI components.
  - **Pages**: Page-level components (routing targets).
  - **Services**: API calls and client-side helpers.
  - **App.tsx**: Application entry point.
  - **package.json**: Dependencies and scripts.

- **Docs**: Documentation, design notes, API specs.

## Getting Started

1. Clone this repository
2. Set up a virtual environment for the backend
3. Install FastAPI, SQLAlchemy, Alembic
4. Run backend with: ^`uvicorn Backend.Presentation.main:app --reload^`
5. Install frontend dependencies with npm or yarn
6. Run frontend with: ^`npm start^`

## Conventions
- PascalCase for folder names
- snake_case for Python files
- camelCase for JavaScript/TypeScript