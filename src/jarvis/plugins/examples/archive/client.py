import os
import shutil
import tarfile
import zipfile


# ============================================================
# ZIP
# ============================================================

def zip_create(output, files):
    try:
        with zipfile.ZipFile(
            output,
            "w",
            zipfile.ZIP_DEFLATED,
        ) as archive:

            for path in files:

                if not os.path.exists(path):
                    return False, f"File not found: {path}"

                archive.write(
                    path,
                    arcname=os.path.basename(path),
                )

        return True, f"Created: {output}"

    except Exception as e:
        return False, f"ZIP error: {e}"


def zip_extract(archive, destination="."):
    try:
        if not os.path.isfile(archive):
            return False, f"Archive not found: {archive}"

        os.makedirs(destination, exist_ok=True)

        with zipfile.ZipFile(archive, "r") as zip_file:
            zip_file.extractall(destination)

        return True, f"Extracted to: {destination}"

    except zipfile.BadZipFile:
        return False, "Invalid ZIP archive."

    except Exception as e:
        return False, f"ZIP extraction error: {e}"


# ============================================================
# TAR
# ============================================================

def tar_create(output, files):
    try:
        with tarfile.open(output, "w:gz") as archive:

            for path in files:

                if not os.path.exists(path):
                    return False, f"File not found: {path}"

                archive.add(
                    path,
                    arcname=os.path.basename(path),
                )

        return True, f"Created: {output}"

    except Exception as e:
        return False, f"TAR error: {e}"


def tar_extract(archive, destination="."):
    try:
        if not os.path.isfile(archive):
            return False, f"Archive not found: {archive}"

        os.makedirs(destination, exist_ok=True)

        with tarfile.open(archive, "r:*") as tar:
            tar.extractall(destination)

        return True, f"Extracted to: {destination}"

    except tarfile.ReadError:
        return False, "Invalid TAR archive."

    except Exception as e:
        return False, f"TAR extraction error: {e}"


# ============================================================
# Inspect
# ============================================================

def archive_list(archive):
    try:

        if zipfile.is_zipfile(archive):

            with zipfile.ZipFile(archive, "r") as z:
                return True, "\n".join(z.namelist())

        if tarfile.is_tarfile(archive):

            with tarfile.open(archive, "r:*") as tar:
                return True, "\n".join(
                    member.name
                    for member in tar.getmembers()
                )

        return False, "Unsupported or invalid archive."

    except Exception as e:
        return False, f"Archive error: {e}"