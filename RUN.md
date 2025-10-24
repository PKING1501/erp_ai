
# Run sample tests
python run_samples.py "python factory/main.py" "python belts/main.py"

# Run pytest
FACTORY_CMD="python factory/main.py" BELTS_CMD="python belts/main.py" pytest -q
