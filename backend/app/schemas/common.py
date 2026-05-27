from pydantic import BaseModel


class PaginationParams(BaseModel):
    page: int = 1
    per_page: int = 20

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.per_page


class PaginatedResponse(BaseModel):
    page: int
    per_page: int
    total_items: int
    total_pages: int


class MessageResponse(BaseModel):
    message: str
