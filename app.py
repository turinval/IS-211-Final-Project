import os
import sqlite3
import requests
from flask import Flask, render_template, request, redirect, url_for, session, flash

app = Flask(__name__)
app.secret_key = 'is211_super_secret_key'

# Anchor paths to this file's directory (works locally and on PythonAnywhere)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'database.db')
SCHEMA_PATH = os.path.join(BASE_DIR, 'schema.sql')


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create database.db from schema.sql if it does not exist yet."""
    if not os.path.exists(DB_PATH):
        conn = get_db_connection()
        with open(SCHEMA_PATH, 'r', encoding='utf-8') as f:
            conn.executescript(f.read())
        conn.commit()
        conn.close()


# Automatically initialize the database on startup
init_db()


@app.route('/')
def index():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn = get_db_connection()
    books = conn.execute(
        'SELECT * FROM books WHERE user_id = ? ORDER BY id DESC',
        (session['user_id'],)
    ).fetchall()
    conn.close()

    return render_template('index.html', books=books, search_results=None)


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '').strip()

        conn = get_db_connection()
        user = conn.execute(
            'SELECT * FROM users WHERE username = ? AND password = ?',
            (username, password)
        ).fetchone()
        conn.close()

        if user:
            session['user_id'] = user['id']
            session['username'] = user['username']
            return redirect(url_for('index'))
        else:
            flash('Invalid username or password. Please try again.', 'error')

    return render_template('login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))

@app.route('/search', methods=['POST'])
def search():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    query = request.form.get('query', '').strip()
    search_type = request.form.get('search_type', 'isbn')

    if not query:
        flash('Please enter an ISBN or book title to search.', 'error')
        return redirect(url_for('index'))

    search_results = []

    # 1. Try Google Books API first
    api_query = f'isbn:{query}' if search_type == 'isbn' else f'intitle:{query}'
    try:
        response = requests.get(
            'https://www.googleapis.com/books/v1/volumes',
            params={'q': api_query},
            headers={'User-Agent': 'IS211BookCatalogue/1.0'},
            timeout=10
        )
        response.raise_for_status()
        data = response.json()

        for item in data.get('items', [])[:5]:
            info = item.get('volumeInfo', {})
            authors_list = info.get('authors', ['Unknown Author'])
            image_links = info.get('imageLinks', {})

            isbn_val = query if search_type == 'isbn' else ''
            for identifier in info.get('industryIdentifiers', []):
                if identifier.get('type') in ('ISBN_13', 'ISBN_10'):
                    isbn_val = identifier.get('identifier', isbn_val)
                    break

            search_results.append({
                'isbn': isbn_val,
                'title': info.get('title', 'Unknown Title'),
                'author': ', '.join(authors_list),
                'page_count': info.get('pageCount', 0),
                'average_rating': info.get('averageRating', 0.0),
                'thumbnail': image_links.get('thumbnail', '')
            })
    except (requests.RequestException, ValueError):
        # 2. Fallback to Open Library API if Google Books fails or rate-limits
        try:
            ol_params = {'isbn': query} if search_type == 'isbn' else {'title': query}
            ol_resp = requests.get(
                'https://openlibrary.org/search.json',
                params=ol_params,
                timeout=10
            )
            ol_resp.raise_for_status()
            ol_data = ol_resp.json()

            for doc in ol_data.get('docs', [])[:5]:
                cover_id = doc.get('cover_i')
                thumb = f'https://covers.openlibrary.org/b/id/{cover_id}-M.jpg' if cover_id else ''
                isbn_list = doc.get('isbn', [])
                search_results.append({
                    'isbn': isbn_list[0] if isbn_list else query,
                    'title': doc.get('title', 'Unknown Title'),
                    'author': ', '.join(doc.get('author_name', ['Unknown Author'])),
                    'page_count': doc.get('number_of_pages_median', 0),
                    'average_rating': round(doc.get('ratings_average', 0.0), 1),
                    'thumbnail': thumb
                })
        except (requests.RequestException, ValueError):
            flash('Error connecting to book search APIs. Please try again.', 'error')
            return redirect(url_for('index'))

    if not search_results:
        flash(f'No books found for "{query}".', 'error')
        return redirect(url_for('index'))

    conn = get_db_connection()
    books = conn.execute(
        'SELECT * FROM books WHERE user_id = ? ORDER BY id DESC',
        (session['user_id'],)
    ).fetchall()
    conn.close()

    return render_template('index.html', books=books, search_results=search_results)



@app.route('/add', methods=['POST'])
def add_book():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    isbn = request.form.get('isbn', '')
    title = request.form.get('title', 'Unknown Title')
    author = request.form.get('author', 'Unknown Author')
    page_count = request.form.get('page_count', 0)
    average_rating = request.form.get('average_rating', 0.0)
    thumbnail = request.form.get('thumbnail', '')

    conn = get_db_connection()
    conn.execute(
        '''INSERT INTO books (user_id, isbn, title, author, page_count, average_rating, thumbnail)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (session['user_id'], isbn, title, author, page_count, average_rating, thumbnail)
    )
    conn.commit()
    conn.close()

    flash(f'Added "{title}" to your catalogue!', 'success')
    return redirect(url_for('index'))


@app.route('/delete/<int:book_id>', methods=['POST'])
def delete_book(book_id):
    if 'user_id' not in session:
        return redirect(url_for('login'))

    conn = get_db_connection()
    conn.execute(
        'DELETE FROM books WHERE id = ? AND user_id = ?',
        (book_id, session['user_id'])
    )
    conn.commit()
    conn.close()

    flash('Book removed from your catalogue.', 'info')
    return redirect(url_for('index'))


if __name__ == '__main__':
    app.run(debug=True)