from rest_framework.exceptions import APIException


class Problem(APIException):
    def __init__(self, code, message, status=400, fields=None):
        self.status_code = status
        self.detail = {"code": code, "message": message}
        if fields:
            self.detail["fields"] = fields
