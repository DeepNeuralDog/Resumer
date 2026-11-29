"""Database connection and operations using local SQLite."""
from contextlib import contextmanager
import logging
import os
import sqlite3

from app.config import settings


class DatabaseConnectionError(Exception):
    """Raised when unable to connect to the database."""
    pass


def database_path() -> str:
    """Return the absolute path to the SQLite database file."""
    return os.path.abspath(os.path.expanduser(settings.SQLITE_DB_PATH))


def get_connection() -> sqlite3.Connection:
    """
    Open a SQLite connection with the pragmas this app relies on.

    Raises:
        DatabaseConnectionError: If the database file cannot be opened.
    """
    path = database_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    
    try:
        conn = sqlite3.connect(path, timeout=5)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        return conn
    except sqlite3.Error as e:
        logging.error(f"Unable to open SQLite database at {path}: {e}")
        raise DatabaseConnectionError(
            f"Unable to open SQLite database at {path}: {e}"
        ) from e


@contextmanager
def get_db():
    """Context manager for a per-request SQLite connection."""
    conn = get_connection()
    
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def row_to_dict(cursor_description: list, row: tuple) -> dict | None:
    """Convert a database row to a dictionary."""
    if row is None:
        return None
    columns = [col[0] for col in cursor_description]
    return dict(zip(columns, row))


def rows_to_dicts(cursor_description: list, rows: list) -> list[dict]:
    """Convert multiple database rows to dictionaries."""
    return [row_to_dict(cursor_description, row) for row in rows]


def fetch_one(conn, query: str, params: tuple = ()) -> dict | None:
    """Execute a query and fetch one row as a dictionary."""
    cursor = conn.execute(query, params)
    row = cursor.fetchone()
    if row is None:
        return None
    return row_to_dict(cursor.description, row)


def fetch_all(conn, query: str, params: tuple = ()) -> list[dict]:
    """Execute a query and fetch all rows as dictionaries."""
    cursor = conn.execute(query, params)
    rows = cursor.fetchall()
    return rows_to_dicts(cursor.description, rows)


def execute(conn, query: str, params: tuple = ()) -> int:
    """Execute a query and return the lastrowid."""
    cursor = conn.execute(query, params)
    conn.commit()
    return cursor.lastrowid


def init_database():
    """Initialize database with schema."""
    with get_db() as conn:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = NORMAL")
        
        # Users table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                phone TEXT,
                location TEXT,
                linkedin TEXT,
                linkedin_blocked INTEGER DEFAULT 0,
                github TEXT,
                website TEXT,
                profile_picture_base64 TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            )
        """)
        
        # Add profile_picture_base64 column if it doesn't exist (migration)
        try:
            conn.execute("ALTER TABLE users ADD COLUMN profile_picture_base64 TEXT")
            conn.commit()
        except Exception:
            pass  # Column already exists

        # Add linkedin_blocked column if it doesn't exist (migration)
        try:
            conn.execute("ALTER TABLE users ADD COLUMN linkedin_blocked INTEGER DEFAULT 0")
            conn.commit()
        except Exception:
            pass  # Column already exists
        
        # Skills table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS skills (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                skill_name TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE(skill_name, user_id)
            )
        """)
        
        # Skill bullets table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS skill_bullets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                skill_id INTEGER NOT NULL,
                FOREIGN KEY (skill_id) REFERENCES skills(id) ON DELETE CASCADE,
                UNIQUE(text, skill_id)
            )
        """)
        
        # Experiences table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS experiences (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                experience_name TEXT NOT NULL,
                start_year TEXT,
                end_year TEXT,
                ongoing INTEGER DEFAULT 0,
                user_id INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)
        
        # Experience bullets table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS experience_bullets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                experience_id INTEGER NOT NULL,
                FOREIGN KEY (experience_id) REFERENCES experiences(id) ON DELETE CASCADE,
                UNIQUE(text, experience_id)
            )
        """)
        
        # Projects table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_name TEXT NOT NULL,
                github_link TEXT,
                user_id INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)
        
        # Project bullets table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS project_bullets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                project_id INTEGER NOT NULL,
                FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
                UNIQUE(text, project_id)
            )
        """)
        
        # Education table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS education (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                education_name TEXT NOT NULL,
                institution TEXT NOT NULL,
                start TEXT,
                end TEXT,
                grade TEXT,
                user_id INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)
        
        # References table (using 'user_references' since 'references' is a reserved keyword)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS user_references (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referer_name TEXT NOT NULL,
                referer_institute TEXT NOT NULL,
                position TEXT,
                connection_type TEXT,
                institution_url TEXT,
                user_id INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
            )
        """)
        
        # Summaries table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
                UNIQUE(text, user_id)
            )
        """)
        
        # Skill versions table - for ATS-optimized variants of skills
        conn.execute("""
            CREATE TABLE IF NOT EXISTS skill_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                skill_id INTEGER NOT NULL,
                version_name TEXT,
                is_base INTEGER DEFAULT 0,
                job_description_summary TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (skill_id) REFERENCES skills(id) ON DELETE CASCADE
            )
        """)
        
        # Skill version bullets table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS skill_version_bullets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                skill_version_id INTEGER NOT NULL,
                FOREIGN KEY (skill_version_id) REFERENCES skill_versions(id) ON DELETE CASCADE
            )
        """)
        
        # Project versions table - for ATS-optimized variants of projects
        conn.execute("""
            CREATE TABLE IF NOT EXISTS project_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                project_id INTEGER NOT NULL,
                version_name TEXT,
                is_base INTEGER DEFAULT 0,
                job_description_summary TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
            )
        """)
        
        # Project version bullets table
        conn.execute("""
            CREATE TABLE IF NOT EXISTS project_version_bullets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                text TEXT NOT NULL,
                project_version_id INTEGER NOT NULL,
                FOREIGN KEY (project_version_id) REFERENCES project_versions(id) ON DELETE CASCADE
            )
        """)
        
        conn.commit()
        
        # Run migration to create base versions for existing skills/projects
        _migrate_existing_to_versions(conn)


# =============================================================================
# USER CRUD OPERATIONS
# =============================================================================

def get_user_by_email(conn, email: str) -> dict | None:
    """Get a user by email."""
    return fetch_one(conn, "SELECT * FROM users WHERE email = ?", (email,))


def get_user_by_id(conn, user_id: int) -> dict | None:
    """Get a user by ID."""
    return fetch_one(conn, "SELECT * FROM users WHERE id = ?", (user_id,))


def create_user(conn, name: str, email: str, password_hash: str, 
                phone: str = None, location: str = None, linkedin: str = None,
                linkedin_blocked: bool = False, github: str = None, website: str = None) -> int:
    """Create a new user and return the user ID."""
    cursor = conn.execute(
        """INSERT INTO users (name, email, password_hash, phone, location, linkedin, linkedin_blocked, github, website)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (name, email, password_hash, phone, location, linkedin, 1 if linkedin_blocked else 0, github, website)
    )
    conn.commit()
    return cursor.lastrowid


def update_user(conn, user_id: int, name: str, email: str, phone: str = None,
                location: str = None, linkedin: str = None, linkedin_blocked: bool = False,
                github: str = None, website: str = None, password_hash: str = None) -> None:
    """Update a user's profile."""
    if password_hash:
        conn.execute(
            """UPDATE users SET name = ?, email = ?, phone = ?, location = ?, 
               linkedin = ?, linkedin_blocked = ?, github = ?, website = ?, password_hash = ? WHERE id = ?""",
            (name, email, phone, location, linkedin, 1 if linkedin_blocked else 0, github, website, password_hash, user_id)
        )
    else:
        conn.execute(
            """UPDATE users SET name = ?, email = ?, phone = ?, location = ?, 
               linkedin = ?, linkedin_blocked = ?, github = ?, website = ? WHERE id = ?""",
            (name, email, phone, location, linkedin, 1 if linkedin_blocked else 0, github, website, user_id)
        )
    conn.commit()


# =============================================================================
# SUMMARIES CRUD OPERATIONS
# =============================================================================

def get_summaries(conn, user_id: int, query: str = None) -> list[dict]:
    """Get all summaries for a user, optionally filtered by query."""
    if query:
        return fetch_all(
            conn,
            "SELECT * FROM summaries WHERE user_id = ? AND text LIKE ? ORDER BY id DESC",
            (user_id, f"%{query}%")
        )
    return fetch_all(
        conn, 
        "SELECT * FROM summaries WHERE user_id = ? ORDER BY id DESC", 
        (user_id,)
    )


def get_summary_by_id(conn, summary_id: int, user_id: int) -> dict | None:
    """Get a summary by ID and user ID."""
    return fetch_one(
        conn, 
        "SELECT * FROM summaries WHERE id = ? AND user_id = ?", 
        (summary_id, user_id)
    )


def get_summary_by_text(conn, text: str, user_id: int) -> dict | None:
    """Get a summary by text and user ID."""
    return fetch_one(
        conn, 
        "SELECT * FROM summaries WHERE text = ? AND user_id = ?", 
        (text, user_id)
    )


def create_summary(conn, text: str, user_id: int) -> int:
    """Create a new summary and return its ID."""
    cursor = conn.execute(
        "INSERT INTO summaries (text, user_id) VALUES (?, ?)",
        (text, user_id)
    )
    conn.commit()
    return cursor.lastrowid


def update_summary(conn, summary_id: int, text: str) -> None:
    """Update a summary's text."""
    conn.execute("UPDATE summaries SET text = ? WHERE id = ?", (text, summary_id))
    conn.commit()


def delete_summary(conn, summary_id: int) -> None:
    """Delete a summary."""
    conn.execute("DELETE FROM summaries WHERE id = ?", (summary_id,))
    conn.commit()


# =============================================================================
# SKILLS CRUD OPERATIONS
# =============================================================================

def get_skills(conn, user_id: int, query: str = None) -> list[dict]:
    """Get all skills for a user with their bullets."""
    if query:
        skills = fetch_all(
            conn,
            "SELECT * FROM skills WHERE user_id = ? AND skill_name LIKE ? ORDER BY id DESC",
            (user_id, f"%{query}%")
        )
    else:
        skills = fetch_all(
            conn, 
            "SELECT * FROM skills WHERE user_id = ? ORDER BY id DESC", 
            (user_id,)
        )
    
    # Fetch bullets for each skill
    for skill in skills:
        bullets = fetch_all(
            conn,
            "SELECT text FROM skill_bullets WHERE skill_id = ?",
            (skill["id"],)
        )
        skill["bullet_points"] = [b["text"] for b in bullets]
    
    return skills


def get_skill_by_id(conn, skill_id: int, user_id: int) -> dict | None:
    """Get a skill by ID and user ID."""
    skill = fetch_one(
        conn, 
        "SELECT * FROM skills WHERE id = ? AND user_id = ?", 
        (skill_id, user_id)
    )
    if skill:
        bullets = fetch_all(
            conn,
            "SELECT text FROM skill_bullets WHERE skill_id = ?",
            (skill_id,)
        )
        skill["bullet_points"] = [b["text"] for b in bullets]
    return skill


def get_skill_by_name(conn, skill_name: str, user_id: int) -> dict | None:
    """Get a skill by name and user ID."""
    return fetch_one(
        conn, 
        "SELECT * FROM skills WHERE skill_name = ? AND user_id = ?", 
        (skill_name, user_id)
    )


def create_skill(conn, skill_name: str, user_id: int, bullet_points: list[str] = None) -> int:
    """Create a new skill with bullets and return its ID."""
    cursor = conn.execute(
        "INSERT INTO skills (skill_name, user_id) VALUES (?, ?)",
        (skill_name, user_id)
    )
    skill_id = cursor.lastrowid
    
    if bullet_points:
        for point in bullet_points:
            conn.execute(
                "INSERT INTO skill_bullets (text, skill_id) VALUES (?, ?)",
                (point, skill_id)
            )
    
    conn.commit()
    return skill_id


def update_skill(conn, skill_id: int, skill_name: str, bullet_points: list[str] = None) -> None:
    """Update a skill's name and bullets."""
    conn.execute("UPDATE skills SET skill_name = ? WHERE id = ?", (skill_name, skill_id))
    
    # Delete existing bullets and re-insert
    conn.execute("DELETE FROM skill_bullets WHERE skill_id = ?", (skill_id,))
    
    if bullet_points:
        for point in bullet_points:
            conn.execute(
                "INSERT INTO skill_bullets (text, skill_id) VALUES (?, ?)",
                (point, skill_id)
            )
    
    conn.commit()


def delete_skill(conn, skill_id: int) -> None:
    """Delete a skill (bullets will cascade)."""
    conn.execute("DELETE FROM skills WHERE id = ?", (skill_id,))
    conn.commit()


def get_skill_bullets(conn, skill_id: int, query: str = None) -> list[str]:
    """Get bullets for a skill, optionally filtered by query."""
    if query:
        bullets = fetch_all(
            conn,
            "SELECT text FROM skill_bullets WHERE skill_id = ? AND text LIKE ?",
            (skill_id, f"%{query}%")
        )
    else:
        bullets = fetch_all(
            conn,
            "SELECT text FROM skill_bullets WHERE skill_id = ?",
            (skill_id,)
        )
    return [b["text"] for b in bullets]


# =============================================================================
# EXPERIENCES CRUD OPERATIONS
# =============================================================================

def get_experiences(conn, user_id: int, query: str = None) -> list[dict]:
    """Get all experiences for a user with their bullets."""
    if query:
        experiences = fetch_all(
            conn,
            "SELECT * FROM experiences WHERE user_id = ? AND experience_name LIKE ? ORDER BY id DESC",
            (user_id, f"%{query}%")
        )
    else:
        experiences = fetch_all(
            conn, 
            "SELECT * FROM experiences WHERE user_id = ? ORDER BY id DESC", 
            (user_id,)
        )
    
    # Fetch bullets for each experience
    for exp in experiences:
        bullets = fetch_all(
            conn,
            "SELECT text FROM experience_bullets WHERE experience_id = ?",
            (exp["id"],)
        )
        exp["bullet_points"] = [b["text"] for b in bullets]
    
    return experiences


def get_experience_by_id(conn, experience_id: int, user_id: int) -> dict | None:
    """Get an experience by ID and user ID."""
    exp = fetch_one(
        conn, 
        "SELECT * FROM experiences WHERE id = ? AND user_id = ?", 
        (experience_id, user_id)
    )
    if exp:
        bullets = fetch_all(
            conn,
            "SELECT text FROM experience_bullets WHERE experience_id = ?",
            (experience_id,)
        )
        exp["bullet_points"] = [b["text"] for b in bullets]
    return exp


def get_experience_by_details(conn, experience_name: str, start_year: str, 
                               end_year: str, user_id: int) -> dict | None:
    """Get an experience by details."""
    return fetch_one(
        conn,
        """SELECT * FROM experiences WHERE experience_name = ? AND start_year = ? 
           AND end_year = ? AND user_id = ?""",
        (experience_name, start_year, end_year, user_id)
    )


def create_experience(conn, experience_name: str, user_id: int, 
                      start_year: str = None, end_year: str = None,
                      bullet_points: list[str] = None) -> int:
    """Create a new experience with bullets and return its ID."""
    cursor = conn.execute(
        "INSERT INTO experiences (experience_name, start_year, end_year, user_id) VALUES (?, ?, ?, ?)",
        (experience_name, start_year, end_year, user_id)
    )
    exp_id = cursor.lastrowid
    
    if bullet_points:
        for point in bullet_points:
            conn.execute(
                "INSERT INTO experience_bullets (text, experience_id) VALUES (?, ?)",
                (point, exp_id)
            )
    
    conn.commit()
    return exp_id


def update_experience(conn, experience_id: int, experience_name: str,
                     start_year: str = None, end_year: str = None,
                     bullet_points: list[str] = None) -> None:
    """Update an experience's details and bullets."""
    conn.execute(
        "UPDATE experiences SET experience_name = ?, start_year = ?, end_year = ? WHERE id = ?",
        (experience_name, start_year, end_year, experience_id)
    )
    
    # Delete existing bullets and re-insert
    conn.execute("DELETE FROM experience_bullets WHERE experience_id = ?", (experience_id,))
    
    if bullet_points:
        for point in bullet_points:
            conn.execute(
                "INSERT INTO experience_bullets (text, experience_id) VALUES (?, ?)",
                (point, experience_id)
            )
    
    conn.commit()


def delete_experience(conn, experience_id: int) -> None:
    """Delete an experience (bullets will cascade)."""
    conn.execute("DELETE FROM experiences WHERE id = ?", (experience_id,))
    conn.commit()


def get_experience_bullets(conn, experience_id: int, query: str = None) -> list[str]:
    """Get bullets for an experience, optionally filtered by query."""
    if query:
        bullets = fetch_all(
            conn,
            "SELECT text FROM experience_bullets WHERE experience_id = ? AND text LIKE ?",
            (experience_id, f"%{query}%")
        )
    else:
        bullets = fetch_all(
            conn,
            "SELECT text FROM experience_bullets WHERE experience_id = ?",
            (experience_id,)
        )
    return [b["text"] for b in bullets]


# =============================================================================
# PROJECTS CRUD OPERATIONS
# =============================================================================

def get_projects(conn, user_id: int, query: str = None) -> list[dict]:
    """Get all projects for a user with their bullets."""
    if query:
        projects = fetch_all(
            conn,
            "SELECT * FROM projects WHERE user_id = ? AND project_name LIKE ? ORDER BY id DESC",
            (user_id, f"%{query}%")
        )
    else:
        projects = fetch_all(
            conn, 
            "SELECT * FROM projects WHERE user_id = ? ORDER BY id DESC", 
            (user_id,)
        )
    
    # Fetch bullets for each project
    for proj in projects:
        bullets = fetch_all(
            conn,
            "SELECT text FROM project_bullets WHERE project_id = ?",
            (proj["id"],)
        )
        proj["bullet_points"] = [b["text"] for b in bullets]
    
    return projects


def get_project_by_id(conn, project_id: int, user_id: int) -> dict | None:
    """Get a project by ID and user ID."""
    proj = fetch_one(
        conn, 
        "SELECT * FROM projects WHERE id = ? AND user_id = ?", 
        (project_id, user_id)
    )
    if proj:
        bullets = fetch_all(
            conn,
            "SELECT text FROM project_bullets WHERE project_id = ?",
            (project_id,)
        )
        proj["bullet_points"] = [b["text"] for b in bullets]
    return proj


def get_project_by_details(conn, project_name: str, github_link: str, user_id: int) -> dict | None:
    """Get a project by details."""
    return fetch_one(
        conn,
        "SELECT * FROM projects WHERE project_name = ? AND github_link = ? AND user_id = ?",
        (project_name, github_link, user_id)
    )


def create_project(conn, project_name: str, user_id: int, 
                   github_link: str = None, bullet_points: list[str] = None) -> int:
    """Create a new project with bullets and return its ID."""
    cursor = conn.execute(
        "INSERT INTO projects (project_name, github_link, user_id) VALUES (?, ?, ?)",
        (project_name, github_link, user_id)
    )
    proj_id = cursor.lastrowid
    
    if bullet_points:
        for point in bullet_points:
            conn.execute(
                "INSERT INTO project_bullets (text, project_id) VALUES (?, ?)",
                (point, proj_id)
            )
    
    conn.commit()
    return proj_id


def update_project(conn, project_id: int, project_name: str,
                   github_link: str = None, bullet_points: list[str] = None) -> None:
    """Update a project's details and bullets."""
    conn.execute(
        "UPDATE projects SET project_name = ?, github_link = ? WHERE id = ?",
        (project_name, github_link, project_id)
    )
    
    # Delete existing bullets and re-insert
    conn.execute("DELETE FROM project_bullets WHERE project_id = ?", (project_id,))
    
    if bullet_points:
        for point in bullet_points:
            conn.execute(
                "INSERT INTO project_bullets (text, project_id) VALUES (?, ?)",
                (point, project_id)
            )
    
    conn.commit()


def delete_project(conn, project_id: int) -> None:
    """Delete a project (bullets will cascade)."""
    conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    conn.commit()


def get_project_bullets(conn, project_id: int, query: str = None) -> list[str]:
    """Get bullets for a project, optionally filtered by query."""
    if query:
        bullets = fetch_all(
            conn,
            "SELECT text FROM project_bullets WHERE project_id = ? AND text LIKE ?",
            (project_id, f"%{query}%")
        )
    else:
        bullets = fetch_all(
            conn,
            "SELECT text FROM project_bullets WHERE project_id = ?",
            (project_id,)
        )
    return [b["text"] for b in bullets]


# =============================================================================
# EDUCATION CRUD OPERATIONS
# =============================================================================

def get_educations(conn, user_id: int, query: str = None) -> list[dict]:
    """Get all education entries for a user."""
    if query:
        return fetch_all(
            conn,
            """SELECT * FROM education WHERE user_id = ? AND 
               (education_name LIKE ? OR institution LIKE ?) ORDER BY id DESC""",
            (user_id, f"%{query}%", f"%{query}%")
        )
    return fetch_all(
        conn, 
        "SELECT * FROM education WHERE user_id = ? ORDER BY id DESC", 
        (user_id,)
    )


def get_education_by_id(conn, education_id: int, user_id: int) -> dict | None:
    """Get an education entry by ID and user ID."""
    return fetch_one(
        conn, 
        "SELECT * FROM education WHERE id = ? AND user_id = ?", 
        (education_id, user_id)
    )


def get_education_by_details(conn, education_name: str, institution: str,
                             start: str, end: str, grade: str, user_id: int) -> dict | None:
    """Get an education entry by details."""
    return fetch_one(
        conn,
        """SELECT * FROM education WHERE education_name = ? AND institution = ? 
           AND start = ? AND end = ? AND grade = ? AND user_id = ?""",
        (education_name, institution, start, end, grade, user_id)
    )


def create_education(conn, education_name: str, institution: str, user_id: int,
                     start: str = None, end: str = None, grade: str = None) -> int:
    """Create a new education entry and return its ID."""
    cursor = conn.execute(
        "INSERT INTO education (education_name, institution, start, end, grade, user_id) VALUES (?, ?, ?, ?, ?, ?)",
        (education_name, institution, start, end, grade, user_id)
    )
    conn.commit()
    return cursor.lastrowid


def update_education(conn, education_id: int, education_name: str, institution: str,
                     start: str = None, end: str = None, grade: str = None) -> None:
    """Update an education entry."""
    conn.execute(
        "UPDATE education SET education_name = ?, institution = ?, start = ?, end = ?, grade = ? WHERE id = ?",
        (education_name, institution, start, end, grade, education_id)
    )
    conn.commit()


def delete_education(conn, education_id: int) -> None:
    """Delete an education entry."""
    conn.execute("DELETE FROM education WHERE id = ?", (education_id,))
    conn.commit()


# =============================================================================
# REFERENCES CRUD OPERATIONS
# =============================================================================

def get_references(conn, user_id: int) -> list[dict]:
    """Get all references for a user."""
    return fetch_all(
        conn, 
        "SELECT * FROM user_references WHERE user_id = ? ORDER BY id DESC", 
        (user_id,)
    )


def get_reference_by_id(conn, reference_id: int, user_id: int) -> dict | None:
    """Get a reference by ID and user ID."""
    return fetch_one(
        conn, 
        "SELECT * FROM user_references WHERE id = ? AND user_id = ?", 
        (reference_id, user_id)
    )


def get_reference_by_details(conn, referer_name: str, referer_institute: str,
                             position: str, connection_type: str, 
                             institution_url: str, user_id: int) -> dict | None:
    """Get a reference by details."""
    return fetch_one(
        conn,
        """SELECT * FROM user_references WHERE referer_name = ? AND referer_institute = ? 
           AND position = ? AND connection_type = ? AND institution_url = ? AND user_id = ?""",
        (referer_name, referer_institute, position, connection_type, institution_url, user_id)
    )


def create_reference(conn, referer_name: str, referer_institute: str, user_id: int,
                     position: str = None, connection_type: str = None,
                     institution_url: str = None) -> int:
    """Create a new reference and return its ID."""
    cursor = conn.execute(
        """INSERT INTO user_references (referer_name, referer_institute, position, 
           connection_type, institution_url, user_id) VALUES (?, ?, ?, ?, ?, ?)""",
        (referer_name, referer_institute, position, connection_type, institution_url, user_id)
    )
    conn.commit()
    return cursor.lastrowid


def update_reference(conn, reference_id: int, referer_name: str, referer_institute: str,
                     position: str = None, connection_type: str = None,
                     institution_url: str = None) -> None:
    """Update a reference."""
    conn.execute(
        """UPDATE user_references SET referer_name = ?, referer_institute = ?, position = ?, 
           connection_type = ?, institution_url = ? WHERE id = ?""",
        (referer_name, referer_institute, position, connection_type, institution_url, reference_id)
    )
    conn.commit()


def delete_reference(conn, reference_id: int) -> None:
    """Delete a reference."""
    conn.execute("DELETE FROM user_references WHERE id = ?", (reference_id,))
    conn.commit()


# =============================================================================
# MIGRATION HELPER
# =============================================================================

def _migrate_existing_to_versions(conn) -> None:
    """
    Migrate existing skills and projects to the versioning system.
    Creates base versions for any skills/projects that don't have versions yet.
    """
    try:
        # Get all skills that don't have a base version
        skills = fetch_all(conn, """
            SELECT s.id, s.skill_name 
            FROM skills s 
            WHERE NOT EXISTS (
                SELECT 1 FROM skill_versions sv WHERE sv.skill_id = s.id AND sv.is_base = 1
            )
        """)
        
        for skill in skills:
            # Create base version
            cursor = conn.execute(
                """INSERT INTO skill_versions (skill_id, version_name, is_base, job_description_summary)
                   VALUES (?, ?, 1, ?)""",
                (skill["id"], "Base Version", None)
            )
            version_id = cursor.lastrowid
            
            # Copy existing bullets to the version
            # skill_bullets uses the canonical skill_id column
            bullets = fetch_all(conn, "SELECT text FROM skill_bullets WHERE skill_id = ?", (skill["id"],))
            for bullet in bullets:
                conn.execute(
                    "INSERT INTO skill_version_bullets (text, skill_version_id) VALUES (?, ?)",
                    (bullet["text"], version_id)
                )
        
        # Get all projects that don't have a base version
        projects = fetch_all(conn, """
            SELECT p.id, p.project_name 
            FROM projects p 
            WHERE NOT EXISTS (
                SELECT 1 FROM project_versions pv WHERE pv.project_id = p.id AND pv.is_base = 1
            )
        """)
        
        for project in projects:
            # Create base version
            cursor = conn.execute(
                """INSERT INTO project_versions (project_id, version_name, is_base, job_description_summary)
                   VALUES (?, ?, 1, ?)""",
                (project["id"], "Base Version", None)
            )
            version_id = cursor.lastrowid
            
            # Copy existing bullets to the version
            # project_bullets uses the canonical project_id column
            bullets = fetch_all(conn, "SELECT text FROM project_bullets WHERE project_id = ?", (project["id"],))
            for bullet in bullets:
                conn.execute(
                    "INSERT INTO project_version_bullets (text, project_version_id) VALUES (?, ?)",
                    (bullet["text"], version_id)
                )
        
        conn.commit()
        logging.info("Migration to versioning system completed successfully")
    except Exception as e:
        logging.warning(f"Migration to versioning system skipped or failed: {e}")
        # Don't raise - migration failures shouldn't prevent app from starting


# =============================================================================
# USER PROFILE PICTURE OPERATIONS
# =============================================================================

def get_user_profile_picture(conn, user_id: int) -> str | None:
    """Get user's profile picture as base64."""
    result = fetch_one(conn, "SELECT profile_picture_base64 FROM users WHERE id = ?", (user_id,))
    if result:
        return result.get("profile_picture_base64")
    return None


def update_user_profile_picture(conn, user_id: int, profile_picture_base64: str | None) -> None:
    """Update user's profile picture."""
    conn.execute(
        "UPDATE users SET profile_picture_base64 = ? WHERE id = ?",
        (profile_picture_base64, user_id)
    )
    conn.commit()


# =============================================================================
# SKILL VERSIONS CRUD OPERATIONS
# =============================================================================

def get_skill_versions(conn, skill_id: int) -> list[dict]:
    """Get all versions for a skill."""
    versions = fetch_all(
        conn,
        "SELECT * FROM skill_versions WHERE skill_id = ? ORDER BY is_base DESC, created_at DESC",
        (skill_id,)
    )
    
    # Fetch bullets for each version
    for version in versions:
        bullets = fetch_all(
            conn,
            "SELECT text FROM skill_version_bullets WHERE skill_version_id = ?",
            (version["id"],)
        )
        version["bullet_points"] = [b["text"] for b in bullets]
    
    return versions


def get_skill_base_version(conn, skill_id: int) -> dict | None:
    """Get the base version for a skill with skill_name included."""
    version = fetch_one(
        conn,
        """SELECT sv.*, s.skill_name 
           FROM skill_versions sv
           JOIN skills s ON s.id = sv.skill_id
           WHERE sv.skill_id = ? AND sv.is_base = 1""",
        (skill_id,)
    )
    
    if version:
        bullets = fetch_all(
            conn,
            "SELECT text FROM skill_version_bullets WHERE skill_version_id = ?",
            (version["id"],)
        )
        version["bullet_points"] = [b["text"] for b in bullets]
    
    return version


def create_skill_version(conn, skill_id: int, bullet_points: list[str],
                         version_name: str = None, is_base: bool = False,
                         job_description_summary: str = None) -> int:
    """Create a new version for a skill with bullets."""
    cursor = conn.execute(
        """INSERT INTO skill_versions (skill_id, version_name, is_base, job_description_summary)
           VALUES (?, ?, ?, ?)""",
        (skill_id, version_name, 1 if is_base else 0, job_description_summary)
    )
    version_id = cursor.lastrowid
    
    for point in bullet_points:
        conn.execute(
            "INSERT INTO skill_version_bullets (text, skill_version_id) VALUES (?, ?)",
            (point, version_id)
        )
    
    conn.commit()
    return version_id


def get_skills_with_base_versions(conn, user_id: int, query: str = None) -> list[dict]:
    """Get all skills for a user with their base version bullets."""
    # skills uses the canonical user_id column
    if query:
        skills = fetch_all(
            conn,
            "SELECT * FROM skills WHERE user_id = ? AND skill_name LIKE ? ORDER BY id DESC",
            (user_id, f"%{query}%")
        )
    else:
        skills = fetch_all(
            conn, 
            "SELECT * FROM skills WHERE user_id = ? ORDER BY id DESC", 
            (user_id,)
        )
    
    # Fetch base version bullets for each skill
    for skill in skills:
        base_version = get_skill_base_version(conn, skill["id"])
        if base_version:
            skill["bullet_points"] = base_version["bullet_points"]
        else:
            # Fallback to old skill_bullets table
            # skill_bullets uses the canonical skill_id column
            bullets = fetch_all(
                conn,
                "SELECT text FROM skill_bullets WHERE skill_id = ?",
                (skill["id"],)
            )
            skill["bullet_points"] = [b["text"] for b in bullets]
    
    return skills


def get_or_create_skill_with_version(conn, skill_name: str, user_id: int, 
                                      bullet_points: list[str],
                                      version_name: str = None,
                                      is_base: bool = False,
                                      job_description_summary: str = None) -> tuple[int, int]:
    """
    Get or create a skill, then create a new version for it.
    Returns (skill_id, version_id).
    """
    # Check if skill exists
    # skills uses the canonical user_id column
    existing = fetch_one(
        conn,
        "SELECT * FROM skills WHERE skill_name = ? AND user_id = ?",
        (skill_name, user_id)
    )
    
    if existing:
        skill_id = existing["id"]
    else:
        # Create new skill
        # skills uses the canonical user_id column
        cursor = conn.execute(
            "INSERT INTO skills (skill_name, user_id) VALUES (?, ?)",
            (skill_name, user_id)
        )
        skill_id = cursor.lastrowid
    
    # Create version
    version_id = create_skill_version(
        conn, skill_id, bullet_points,
        version_name=version_name,
        is_base=is_base,
        job_description_summary=job_description_summary
    )
    
    return skill_id, version_id


def set_skill_version_as_base(conn, skill_id: int, version_id: int) -> bool:
    """
    Mark a specific version as the base version (and unmark others).
    Returns True if successful, False if version not found.
    """
    # Verify the version exists and belongs to this skill
    version = fetch_one(
        conn,
        "SELECT * FROM skill_versions WHERE id = ? AND skill_id = ?",
        (version_id, skill_id)
    )
    if not version:
        return False
    
    # Unmark all versions for this skill
    conn.execute(
        "UPDATE skill_versions SET is_base = 0 WHERE skill_id = ?",
        (skill_id,)
    )
    # Mark the selected version as base
    conn.execute(
        "UPDATE skill_versions SET is_base = 1 WHERE id = ?",
        (version_id,)
    )
    conn.commit()
    return True


def delete_skill_version(conn, skill_id: int, version_id: int) -> tuple[bool, str]:
    """
    Delete a skill version.
    Cannot delete if it's the only version or if it's the base version.
    Returns (success, message).
    """
    # Check if version exists
    version = fetch_one(
        conn,
        "SELECT * FROM skill_versions WHERE id = ? AND skill_id = ?",
        (version_id, skill_id)
    )
    if not version:
        return False, "Version not found"
    
    # Check if it's the only version
    count = fetch_one(
        conn,
        "SELECT COUNT(*) as cnt FROM skill_versions WHERE skill_id = ?",
        (skill_id,)
    )
    if count["cnt"] <= 1:
        return False, "Cannot delete the only version"
    
    # Check if it's the base version
    if version["is_base"] == 1:
        return False, "Cannot delete the base version. Set another version as base first."
    
    # Delete the version (bullets will cascade)
    conn.execute("DELETE FROM skill_versions WHERE id = ?", (version_id,))
    conn.commit()
    return True, "Version deleted successfully"


def update_base_skill_version(conn, skill_id: int, bullet_points: list[str]) -> bool:
    """
    Update the base version's bullet points directly.
    Used when user manually edits a skill.
    Returns True if successful.
    """
    base_version = get_skill_base_version(conn, skill_id)
    if not base_version:
        return False
    
    version_id = base_version["id"]
    
    # Delete existing bullets
    conn.execute(
        "DELETE FROM skill_version_bullets WHERE skill_version_id = ?",
        (version_id,)
    )
    
    # Insert new bullets
    for point in bullet_points:
        conn.execute(
            "INSERT INTO skill_version_bullets (text, skill_version_id) VALUES (?, ?)",
            (point, version_id)
        )
    
    conn.commit()
    return True


def get_skill_by_id_with_bullets(conn, skill_id: int, user_id: int) -> dict | None:
    """Get a single skill by ID with its base version bullets."""
    skill = fetch_one(
        conn,
        "SELECT * FROM skills WHERE id = ? AND user_id = ?",
        (skill_id, user_id)
    )
    if not skill:
        return None
    
    base_version = get_skill_base_version(conn, skill["id"])
    if base_version:
        skill["bullet_points"] = base_version["bullet_points"]
    else:
        # Fallback to old skill_bullets table
        bullets = fetch_all(
            conn,
            "SELECT text FROM skill_bullets WHERE skill_id = ?",
            (skill["id"],)
        )
        skill["bullet_points"] = [b["text"] for b in bullets]
    
    return skill


def get_project_by_id_with_bullets(conn, project_id: int, user_id: int) -> dict | None:
    """Get a single project by ID with its bullets."""
    project = fetch_one(
        conn,
        "SELECT * FROM projects WHERE id = ? AND user_id = ?",
        (project_id, user_id)
    )
    if not project:
        return None
    
    # Get bullets from the old project_bullets table (projects don't use versioning anymore)
    bullets = fetch_all(
        conn,
        "SELECT text FROM project_bullets WHERE project_id = ?",
        (project["id"],)
    )
    project["bullet_points"] = [b["text"] for b in bullets]
    
    return project


# =============================================================================
# PROJECT CRUD OPERATIONS (SIMPLIFIED - NO VERSIONING)
# =============================================================================

def get_projects_simple(conn, user_id: int, query: str = None) -> list[dict]:
    """Get all projects for a user with their bullets (no versioning)."""
    if query:
        projects = fetch_all(
            conn,
            "SELECT * FROM projects WHERE user_id = ? AND project_name LIKE ? ORDER BY id DESC",
            (user_id, f"%{query}%")
        )
    else:
        projects = fetch_all(
            conn, 
            "SELECT * FROM projects WHERE user_id = ? ORDER BY id DESC", 
            (user_id,)
        )
    
    # Fetch bullets for each project from the old project_bullets table
    for project in projects:
        bullets = fetch_all(
            conn,
            "SELECT text FROM project_bullets WHERE project_id = ?",
            (project["id"],)
        )
        project["bullet_points"] = [b["text"] for b in bullets]
    
    return projects


# =============================================================================
# PROJECT VERSIONS CRUD OPERATIONS (LEGACY - kept for backward compatibility)
# =============================================================================

def get_project_versions(conn, project_id: int) -> list[dict]:
    """Get all versions for a project."""
    versions = fetch_all(
        conn,
        "SELECT * FROM project_versions WHERE project_id = ? ORDER BY is_base DESC, created_at DESC",
        (project_id,)
    )
    
    # Fetch bullets for each version
    for version in versions:
        bullets = fetch_all(
            conn,
            "SELECT text FROM project_version_bullets WHERE project_version_id = ?",
            (version["id"],)
        )
        version["bullet_points"] = [b["text"] for b in bullets]
    
    return versions


def get_project_base_version(conn, project_id: int) -> dict | None:
    """Get the base version for a project."""
    version = fetch_one(
        conn,
        "SELECT * FROM project_versions WHERE project_id = ? AND is_base = 1",
        (project_id,)
    )
    
    if version:
        bullets = fetch_all(
            conn,
            "SELECT text FROM project_version_bullets WHERE project_version_id = ?",
            (version["id"],)
        )
        version["bullet_points"] = [b["text"] for b in bullets]
    
    return version


def create_project_version(conn, project_id: int, bullet_points: list[str],
                           version_name: str = None, is_base: bool = False,
                           job_description_summary: str = None) -> int:
    """Create a new version for a project with bullets."""
    cursor = conn.execute(
        """INSERT INTO project_versions (project_id, version_name, is_base, job_description_summary)
           VALUES (?, ?, ?, ?)""",
        (project_id, version_name, 1 if is_base else 0, job_description_summary)
    )
    version_id = cursor.lastrowid
    
    for point in bullet_points:
        conn.execute(
            "INSERT INTO project_version_bullets (text, project_version_id) VALUES (?, ?)",
            (point, version_id)
        )
    
    conn.commit()
    return version_id


def get_projects_with_base_versions(conn, user_id: int, query: str = None) -> list[dict]:
    """Get all projects for a user with their base version bullets."""
    # projects uses the canonical user_id column
    if query:
        projects = fetch_all(
            conn,
            "SELECT * FROM projects WHERE user_id = ? AND project_name LIKE ? ORDER BY id DESC",
            (user_id, f"%{query}%")
        )
    else:
        projects = fetch_all(
            conn, 
            "SELECT * FROM projects WHERE user_id = ? ORDER BY id DESC", 
            (user_id,)
        )
    
    # Fetch base version bullets for each project
    for project in projects:
        base_version = get_project_base_version(conn, project["id"])
        if base_version:
            project["bullet_points"] = base_version["bullet_points"]
        else:
            # Fallback to old project_bullets table
            # project_bullets uses the canonical project_id column
            bullets = fetch_all(
                conn,
                "SELECT text FROM project_bullets WHERE project_id = ?",
                (project["id"],)
            )
            project["bullet_points"] = [b["text"] for b in bullets]
    
    return projects


def get_or_create_project_with_version(conn, project_name: str, user_id: int,
                                        bullet_points: list[str],
                                        github_link: str = None,
                                        version_name: str = None,
                                        is_base: bool = False,
                                        job_description_summary: str = None) -> tuple[int, int]:
    """
    Get or create a project, then create a new version for it.
    Returns (project_id, version_id).
    """
    # Check if project exists
    # projects uses the canonical user_id column
    existing = fetch_one(
        conn,
        "SELECT * FROM projects WHERE project_name = ? AND user_id = ?",
        (project_name, user_id)
    )
    
    if existing:
        project_id = existing["id"]
        # Update github_link if provided
        if github_link:
            conn.execute(
                "UPDATE projects SET github_link = ? WHERE id = ?",
                (github_link, project_id)
            )
    else:
        # Create new project
        # projects uses the canonical user_id column
        cursor = conn.execute(
            "INSERT INTO projects (project_name, github_link, user_id) VALUES (?, ?, ?)",
            (project_name, github_link, user_id)
        )
        project_id = cursor.lastrowid
    
    # Create version
    version_id = create_project_version(
        conn, project_id, bullet_points,
        version_name=version_name,
        is_base=is_base,
        job_description_summary=job_description_summary
    )
    
    return project_id, version_id
