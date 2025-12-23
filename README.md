# Release Manager

**Release Manager** is a Python tool to automate versioned software releases by integrating GitHub and Jira.

---

## Installing Dependencies by Stage

The project uses `pyproject.toml` to manage dependencies. You can install them selectively depending on your purpose.

### 1. Runtime Dependencies (required to run the package)

```bash
pip install -e .
```

This installs only the dependencies required for the package to work (i.e., non-development packages).

### 2. Development Dependencies (for contributors / testing / linting)

```bash
pip install -e ".[dev]"
```

This installs all dev dependencies such as `pytest`, `coverage`, `black`, `ruff`, etc., in addition to runtime dependencies.

### 3. Optional / Extra Dependencies

If you add any optional extras in `pyproject.toml` (e.g., `docs`, `ci`), you can install them like:

```bash
pip install -e ".[docs]"
pip install -e ".[ci]"
```

> Note: This replaces the old `requirements.txt`/`dev-requirements.txt` approach.

### Development Notes (Windows)

If you are on **Windows**, you need **WSL2** (Windows Subsystem for Linux) or **Git Bash/MSYS2** to run the provided scripts and `make` commands.  
This is because the local workflow testing setup relies on:

- GNU Make (`make`)
- Bash scripts (`./scripts/local_devpi_test.sh`)
- Docker + act

⚠️ Running these commands directly in **CMD or PowerShell is not supported**.  
Instead, open a **WSL shell** or **Git Bash terminal** and run:

```bash
make build
make test-workflow
```

## SonarQube Scanner Setup

To ensure consistent code quality checks, the project requires **SonarQube Scanner** for generating reports.

### Installation

#### macOS

```bash
brew install sonar-scanner
```

#### Windows

1. Download [SonarScanner for Windows](https://docs.sonarqube.org/latest/analysis/scan/sonarscanner/).
2. Unzip and add the `bin` folder to your system `PATH`.

#### Linux

```bash
sudo apt-get install sonar-scanner  # if available
# or download the official release and add its `bin` folder to PATH
```

### Verification

You can verify the installation and PATH configuration using the Makefile helper:

```bash
make sonar-setup
```

This target will confirm that `sonar-scanner` is available or provide instructions to install it if missing.

### Optional SonarQube Setup for VSCode

You can optionally use the **SonarQube for IDE** extension in VSCode to get live feedback on code quality.

#### Extension Installation

- Open VSCode → Extensions → Search for `SonarQube for IDE` → Install.

#### Connecting to the Server

- Open the Command Palette (`Ctrl+Shift+P` or `Cmd+Shift+P` on macOS) and select:

```txt
Connect to SonarQube Server
```

- Provide the following information:
  - **Server URL:** `https://<your-enterprice-sonar-url.com>/`
  
After this you will be requested to open the website and Sonar will create a token for you and finalize the extension setup.

- Once connected, SonarQube will provide live feedback in your VSCode editor according to the project’s quality rules.

> Note: This is optional and recommended for developer feedback before running the full CLI scan.

## Local Workflow Testing with DevPI

You can test your GitHub Actions workflow locally using a local DevPI server. This ensures that your package builds, uploads, and is installable before pushing changes to GitHub.

### **Requirements**

- Docker
- `act` CLI (to run GitHub Actions locally)
- Python (optional, for local testing with `act`)

### **Usage**

It is recommended to use the Makefile target for local workflow testing:

```bash
make local-workflow
```

This target will run the `./scripts/ci/local_devpi_test.sh` script and handle the setup and teardown automatically.

Alternatively, you can run the script directly from your project root:

```bash
chmod +x ./scripts/ci/local_devpi_test.sh
./scripts/local_devpi_test.sh
```

This script will:

1. Start a DevPI server container.  
2. Wait until the DevPI server is ready.  
3. Run your GitHub Actions workflow locally using `act`.  
4. Clean up the DevPI container after the test.  
5. Let the workflow handle verification of the package installation.

### **Flow Diagram**

```plaintext
Project Root
     │
     │  ./scripts/local_devpi_test.sh
     ▼
+-------------------+
| Host Machine      |
| - act CLI         |
| - Docker daemon   |
+-------------------+
        │
        │ Docker containers
        ▼
+-------------------+      +-------------------------+
| DevPI Server      |<---->| Python Workflow Runner  |
| Container         |      | (Ubuntu slim + act job)|
| - DevPI server    |      | - Builds package        |
|   (port 3141)     |      | - Uploads to DevPI URL |
+-------------------+      +-------------------------+
        │
        ▼
 LOCAL_PYPI_URL (http://host.docker.internal:3141)
- Used by workflow to upload package
- Verified by installing in workflow container
```

### **Notes**

- The script must be run as `./scripts/ci/local_devpi_test.sh` from the project root if not using the Makefile.  
- Using `make local-workflow` is the preferred and recommended way to run local workflow tests as it wraps the script with additional conveniences.  
- The workflow itself performs package verification; no CLI checks are needed in the DevPI container.  
- The DevPI container is automatically removed after the test, so your environment stays clean.
