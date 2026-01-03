# Conda Environment Setup for Gmail Read Later App

## Quick Start with Conda

### 1. Create the conda environment with Python 3.13

```bash
conda create -n gmail-app python=3.13
```

### 2. Activate the environment

```bash
conda activate gmail-app
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Run the application

```bash
./start_app.sh
```

Or directly:

```bash
python app.py
```

## Managing the Environment

### List all conda environments
```bash
conda env list
```

### Activate the environment
```bash
conda activate gmail-app
```

### Deactivate the environment
```bash
conda deactivate
```

### Remove the environment (if needed)
```bash
conda remove -n gmail-app --all
```

### Export environment (for sharing/backup)
```bash
conda env export > environment.yml
```

### Create environment from export
```bash
conda env create -f environment.yml
```

## Updating Python Version

To update to a newer Python version:

```bash
conda activate gmail-app
conda install python=3.13
```

## Troubleshooting

### If conda command is not found
Make sure conda is initialized for your shell:
```bash
conda init bash  # or zsh, fish, etc.
```

Then restart your terminal or run:
```bash
source ~/.bashrc  # or ~/.zshrc
```

### Verify Python version
```bash
conda activate gmail-app
python --version
```

Should show: `Python 3.13.x`

### Reinstall all packages
```bash
conda activate gmail-app
pip install --force-reinstall -r requirements.txt
```
