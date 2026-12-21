"""
erp_core/exceptions.py

Custom HTTP-friendly domain exceptions used across services.py.
Instead of returning raw Response(...) objects inside business services,
we raise these clean exceptions so Django REST Framework automatically
converts them into proper JSON errors with exact HTTP status codes.
"""

from rest_framework.exceptions import APIException
from rest_framework import status


class ConflictError(APIException):
    """HTTP 409 Conflict — used for stock races, duplicate claims, or invalid state."""
    status_code = status.HTTP_409_CONFLICT
    default_detail = "Operation conflicted with current resource state."
    default_code = "conflict"


class UnprocessableEntityError(APIException):
    """HTTP 422 Unprocessable Entity — used for barcode scan mismatches."""
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    default_detail = "Submitted scan or payload could not be processed."
    default_code = "unprocessable_entity"


class BatchLockedError(APIException):
    """HTTP 423 Locked — used when 3 consecutive wrong scans lock a PutAwayTask."""
    status_code = status.HTTP_423_LOCKED
    default_detail = "Batch is locked after 3 failed scans. Contact Supervisor or Manager."
    default_code = "batch_locked"
