"""
PDF encryption and decryption.

Uses pikepdf's Encryption API, which provides access to the full PDF security
handler specification:

  AES-256 (R=6) — the current standard, recommended for all new files.
  AES-128 (R=4) — included for compatibility with older PDF readers.

The owner password grants unrestricted access to the document; the user password
is required to open it. Permissions are enforced by compliant readers but are not
a cryptographic guarantee — they can be bypassed by software that ignores them.

For decryption, only the user password is needed. If the file uses an owner
password but no user password (open without restriction), pass an empty string.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Literal

import pikepdf

from . import OperationResult
from utils.exceptions import SecurityError, PDFForgeError
from utils.validators import validate_pdf_file, validate_output_path


@dataclass
class SecurityInput:
    """Parameters for encryption or decryption.

    When mode is "encrypt", at least one of user_password or owner_password
    must be non-empty. When mode is "decrypt", user_password is the password
    required to open the file.
    """
    file: Path
    output: Path
    mode: Literal["encrypt", "decrypt"]
    user_password: str = ""
    owner_password: str = ""
    encryption_level: int = 256        # 128 or 256
    # Permission flags — only meaningful during encryption
    allow_print: bool = True
    allow_print_highres: bool = True
    allow_copy: bool = True
    allow_modify: bool = False
    allow_annotations: bool = True
    allow_forms: bool = True


def process_security(inputs: SecurityInput, progress_cb: Callable) -> OperationResult:
    """Encrypt or decrypt a PDF based on the mode field."""
    if inputs.mode == "encrypt":
        return _encrypt(inputs, progress_cb)
    else:
        return _decrypt(inputs, progress_cb)


def _encrypt(inputs: SecurityInput, progress_cb: Callable) -> OperationResult:
    """Apply AES encryption and permission restrictions to a PDF.

    pikepdf maps R=6 to AES-256 and R=4 to AES-128 — both are handled by the
    same Encryption object; only the revision number changes.

    If an owner password is not provided we use the user password for both
    roles, which is the standard behaviour for documents that should be opened
    freely but where editing should be restricted.

    Raises:
        SecurityError: if no password is provided, if the file is already
                       encrypted with an unknown password, or if saving fails.
    """
    validate_pdf_file(inputs.file)
    validate_output_path(inputs.output)

    if not inputs.user_password and not inputs.owner_password:
        raise SecurityError("At least one password must be provided.")

    progress_cb(10, "Opening PDF...")
    try:
        with pikepdf.open(str(inputs.file)) as pdf:
            progress_cb(40, "Encrypting...")
            R = 6 if inputs.encryption_level == 256 else 4

            permissions = pikepdf.Permissions(
                extract=inputs.allow_copy,
                modify_annotation=inputs.allow_annotations,
                modify_assembly=inputs.allow_modify,
                # pikepdf defaults modify_other to True, which would leave
                # general editing allowed even with "allow modify" unchecked.
                modify_other=inputs.allow_modify,
                modify_form=inputs.allow_forms,
                print_lowres=inputs.allow_print,
                print_highres=inputs.allow_print_highres,
            )
            enc = pikepdf.Encryption(
                owner=inputs.owner_password or inputs.user_password,
                user=inputs.user_password,
                R=R,
                allow=permissions,
            )
            progress_cb(70, "Writing encrypted PDF...")
            pdf.save(str(inputs.output), encryption=enc)
    except pikepdf.PasswordError:
        raise SecurityError("Cannot open file — incorrect password.")
    except pikepdf.PdfError as e:
        raise SecurityError(f"Encryption failed: {e}")
    except PDFForgeError:
        raise
    except Exception as e:
        raise SecurityError(f"Unexpected error: {e}")

    size = inputs.output.stat().st_size
    progress_cb(100, "Done")
    alg = "AES-256" if inputs.encryption_level == 256 else "AES-128"
    return OperationResult(
        success=True,
        output_path=inputs.output,
        file_size_after=size,
        message=f"PDF encrypted with {alg}.",
    )


def _decrypt(inputs: SecurityInput, progress_cb: Callable) -> OperationResult:
    """Remove encryption from a PDF and write a plain (unencrypted) copy.

    Raises:
        SecurityError: if the password is wrong or if writing fails.
    """
    validate_pdf_file(inputs.file)
    validate_output_path(inputs.output)

    progress_cb(10, "Attempting decryption...")
    try:
        with pikepdf.open(str(inputs.file), password=inputs.user_password) as pdf:
            progress_cb(60, "Writing decrypted PDF...")
            # Saving without an encryption argument writes a plain PDF
            pdf.save(str(inputs.output))
    except pikepdf.PasswordError:
        raise SecurityError("Incorrect password. Please check and try again.")
    except pikepdf.PdfError as e:
        raise SecurityError(f"Decryption failed: {e}")
    except PDFForgeError:
        raise
    except Exception as e:
        raise SecurityError(f"Unexpected error: {e}")

    size = inputs.output.stat().st_size
    progress_cb(100, "Done")
    return OperationResult(
        success=True,
        output_path=inputs.output,
        file_size_after=size,
        message="PDF decrypted successfully.",
    )
