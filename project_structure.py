from pathlib import Path
PROJECT_NAME=""
folders=[
    "templates",
    "static",
    "database"]
files=[
    "app.py",
    "requirements.txt",
    "README.md",
    ".gitignore",
    ".env",
    "database/__init__.py",
    "utils.py"
]
#create project root directory
root=Path(PROJECT_NAME)
root.mkdir(exist_ok=True)
for folder in folders:
    #create sub directories
    (root/folder).mkdir(parents=True, exist_ok=True)
for file in files:
    path=Path(root/file)
    #create files in the root directory
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.touch()
print(f"Project {PROJECT_NAME} structure created successfully:{root.resolve()}")
