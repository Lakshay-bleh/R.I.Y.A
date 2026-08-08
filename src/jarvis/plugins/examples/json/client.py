import json
import os


# ============================================================
# Read JSON
# ============================================================

def read_json(path):
    try:
        if not os.path.isfile(path):
            return False, f"File not found: {path}"

        with open(path, "r", encoding="utf-8") as file:
            data = json.load(file)

        return True, data

    except json.JSONDecodeError as e:
        return False, f"Invalid JSON: {e}"

    except Exception as e:
        return False, f"JSON error: {e}"


# ============================================================
# Format
# ============================================================

def format_json(path):
    success, data = read_json(path)

    if not success:
        return False, data

    try:
        output = json.dumps(
            data,
            indent=4,
            ensure_ascii=False,
        )

        return True, output

    except Exception as e:
        return False, f"Format error: {e}"


# ============================================================
# Minify
# ============================================================

def minify_json(path):
    success, data = read_json(path)

    if not success:
        return False, data

    try:
        output = json.dumps(
            data,
            separators=(",", ":"),
            ensure_ascii=False,
        )

        return True, output

    except Exception as e:
        return False, f"Minify error: {e}"


# ============================================================
# Validate
# ============================================================

def validate_json(path):
    success, data = read_json(path)

    if not success:
        return False, data

    return True, "Valid JSON."


# ============================================================
# Get
# ============================================================

def json_get(path, key):
    success, data = read_json(path)

    if not success:
        return False, data

    try:
        current = data

        # Supports:
        # user.name
        # user.address.city
        # items.0.name

        for part in key.split("."):

            if isinstance(current, dict):

                if part not in current:
                    return False, f"Key not found: {key}"

                current = current[part]

            elif isinstance(current, list):

                try:
                    index = int(part)
                    current = current[index]

                except (ValueError, IndexError):
                    return False, f"Invalid list index: {part}"

            else:
                return False, f"Cannot access: {part}"

        return True, json.dumps(
            current,
            indent=4,
            ensure_ascii=False,
        )

    except Exception as e:
        return False, f"JSON get error: {e}"


# ============================================================
# Set
# ============================================================

def json_set(path, key, value):
    success, data = read_json(path)

    if not success:
        return False, data

    try:
        try:
            parsed_value = json.loads(value)
        except json.JSONDecodeError:
            parsed_value = value

        parts = key.split(".")

        current = data

        for part in parts[:-1]:

            if isinstance(current, dict):

                if part not in current:
                    current[part] = {}

                current = current[part]

            elif isinstance(current, list):

                index = int(part)
                current = current[index]

            else:
                return False, f"Cannot access: {part}"

        final_key = parts[-1]

        if isinstance(current, dict):

            current[final_key] = parsed_value

        elif isinstance(current, list):

            index = int(final_key)

            if index >= len(current):
                return False, "List index out of range."

            current[index] = parsed_value

        else:
            return False, "Cannot set value."

        with open(path, "w", encoding="utf-8") as file:

            json.dump(
                data,
                file,
                indent=4,
                ensure_ascii=False,
            )

            file.write("\n")

        return True, f"Updated: {path}"

    except Exception as e:
        return False, f"JSON set error: {e}"