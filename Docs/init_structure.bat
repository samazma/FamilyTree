@echo off
set ROOT=C:\Code\FamilyTree

:: Create root folders
mkdir %ROOT%
mkdir %ROOT%\Backend
mkdir %ROOT%\Frontend
mkdir %ROOT%\Docs

:: Backend structure
mkdir %ROOT%\Backend\Presentation
mkdir %ROOT%\Backend\Business
mkdir %ROOT%\Backend\Data
mkdir %ROOT%\Backend\Data\Repositories
mkdir %ROOT%\Backend\Data\Models
mkdir %ROOT%\Backend\Data\Migration
mkdir %ROOT%\Backend\Shared
mkdir %ROOT%\Backend\Tests
mkdir %ROOT%\Backend\Tests\Unit
mkdir %ROOT%\Backend\Tests\Integration

:: Frontend structure
mkdir %ROOT%\Frontend\Components
mkdir %ROOT%\Frontend\Pages
mkdir %ROOT%\Frontend\Services

:: Create placeholder files
echo # FastAPI Endpoints > %ROOT%\Backend\Presentation\__init__.py
echo # Business Logic Layer > %ROOT%\Backend\Business\__init__.py
echo # Data Access Layer > %ROOT%\Backend\Data\__init__.py
echo # Shared Utilities > %ROOT%\Backend\Shared\__init__.py

echo import React from "react"; > %ROOT%\Frontend\App.tsx
echo {} > %ROOT%\Frontend\package.json

:: Create README
(
echo # FamilyTree Project
echo 
echo This project implements a **Family Tree web application** with clear separation of concerns.
echo 
echo ## Folder Structure
echo 
echo - **Backend**: FastAPI-based backend
echo   - **Presentation**: API endpoints (controllers).
echo   - **Business**: Core business logic / services.
echo   - **Data**: Data access layer.
echo     - **Repositories**: Database operations.
echo     - **Models**: ORM models with SQLAlchemy.
echo     - **Migration**: Database migrations (Alembic).
echo   - **Shared**: Config, security, utilities, logging.
echo   - **Tests**: Unit and Integration tests.
echo 
echo - **Frontend**: React-based user interface
echo   - **Components**: Reusable UI components.
echo   - **Pages**: Page-level components (routing targets).
echo   - **Services**: API calls and client-side helpers.
echo   - **App.tsx**: Application entry point.
echo   - **package.json**: Dependencies and scripts.
echo 
echo - **Docs**: Documentation, design notes, API specs.
echo 
echo ## Getting Started
echo 
echo 1. Clone this repository
echo 2. Set up a virtual environment for the backend
echo 3. Install FastAPI, SQLAlchemy, Alembic
echo 4. Run backend with: ^`uvicorn Backend.Presentation.main:app --reload^`
echo 5. Install frontend dependencies with npm or yarn
echo 6. Run frontend with: ^`npm start^`
echo 
echo ## Conventions
echo - PascalCase for folder names
echo - snake_case for Python files
echo - camelCase for JavaScript/TypeScript
) > %ROOT%\README.md

echo Project structure initialized successfully.
pause
