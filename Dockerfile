FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1

COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt

RUN mkdir app
WORKDIR /app
COPY . /app

EXPOSE 8000

# No browser needed: the scraper reads Gumroad over plain HTTP, the data each
# page carries and the JSON calls the site's own pages make.
CMD ["python", "run.py"]
