"""Owned PDF copies, stored inside the portable library."""
import base64
import os
import re
import time
import uuid

from .chess import Chess


class Books:
    def __init__(self, library):
        self.library = library
        with library.connect() as db:
            db.execute('''CREATE TABLE IF NOT EXISTS books (
                id INTEGER PRIMARY KEY, title TEXT NOT NULL, author TEXT NOT NULL DEFAULT '',
                filename TEXT NOT NULL, added_at INTEGER NOT NULL, page INTEGER NOT NULL DEFAULT 1)''')
            db.execute('''CREATE TABLE IF NOT EXISTS book_notes (
                id INTEGER PRIMARY KEY, book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
                page INTEGER NOT NULL, note TEXT NOT NULL DEFAULT '', fen TEXT, created_at INTEGER NOT NULL)''')
            known = {r[1] for r in db.execute('PRAGMA table_info(books)')}
            for column, kind in (('pages', 'INTEGER'), ('opened_at', 'INTEGER'),
                                 ('status', "TEXT NOT NULL DEFAULT 'reading'")):
                if column not in known:
                    db.execute('ALTER TABLE books ADD COLUMN %s %s' % (column, kind))

    def list(self):
        return [dict(r) for r in self.library.connect().execute(
            '''SELECT b.*, (SELECT COUNT(*) FROM book_notes n WHERE n.book_id=b.id) AS notes FROM books b
               ORDER BY status='finished', COALESCE(opened_at, added_at) DESC, title COLLATE NOCASE''')]

    def notes(self, ident):
        return [dict(r) for r in self.library.connect().execute(
            'SELECT * FROM book_notes WHERE book_id=? ORDER BY page, id', (int(ident),))]

    def add_note(self, ident, body):
        note, fen = str(body.get('note', '')).strip()[:4000], str(body.get('fen') or '').strip() or None
        if fen:
            fen = Chess(fen).fen()
        if not note and not fen:
            raise ValueError('Write a note, or set up a position to keep')
        with self.library._write_lock, self.library.connect() as db:
            if not db.execute('SELECT 1 FROM books WHERE id=?', (int(ident),)).fetchone():
                raise ValueError('Book not found')
            db.execute('INSERT INTO book_notes(book_id,page,note,fen,created_at) VALUES(?,?,?,?,?)',
                       (int(ident), self._page(body.get('page')), note, fen, int(time.time())))
        return self.notes(ident)

    def remove_note(self, ident, note):
        with self.library._write_lock, self.library.connect() as db:
            db.execute('DELETE FROM book_notes WHERE id=? AND book_id=?', (int(note), int(ident)))
        return self.notes(ident)

    def remove(self, ident):
        """Take a book off the shelf, with its notes and the library's own copy of the PDF."""
        try:
            path = self.file(ident)
        except ValueError:
            path = None
        with self.library._write_lock, self.library.connect() as db:
            db.execute('DELETE FROM book_notes WHERE book_id=?', (int(ident),))
            if not db.execute('DELETE FROM books WHERE id=?', (int(ident),)).rowcount:
                raise ValueError('Book not found')
        if path:
            os.remove(path)
        return {'deleted': True}

    @staticmethod
    def _page(value):
        return max(1, min(100000, int(value or 1)))

    @staticmethod
    def count_pages(data):
        """The page count a PDF states in the open, or None when it is packed away."""
        counts = [int(n) for n in re.findall(rb'/Type\s*/Pages\b[^>]{0,400}?/Count\s+(\d{1,5})', data)]
        counts += [int(n) for n in re.findall(rb'/Count\s+(\d{1,5})[^>]{0,400}?/Type\s*/Pages\b', data)]
        return max(counts) if counts else (len(re.findall(rb'/Type\s*/Page\b', data)) or None)

    def add(self, body):
        title=str(body.get('title','')).strip()[:250]
        if not title:
            raise ValueError('Give the book a title')
        encoded=body.get('data','')
        if len(encoded)>180*1024*1024:
            raise ValueError('PDFs must be smaller than 128 MB')
        data=base64.b64decode(encoded,validate=True)
        if not data.startswith(b'%PDF-') or len(data)>128*1024*1024:
            raise ValueError('Choose a PDF smaller than 128 MB')
        folder=os.path.join(self.library.dir,'books')
        os.makedirs(folder,exist_ok=True)
        filename=uuid.uuid4().hex+'.pdf'
        path=os.path.join(folder,filename)
        try:
            with open(path,'xb') as handle:
                handle.write(data)
            with self.library._write_lock,self.library.connect() as db:
                ident=db.execute('INSERT INTO books(title,author,filename,added_at,pages) VALUES(?,?,?,?,?)',
                    (title,str(body.get('author','')).strip()[:250],filename,int(time.time()),self.count_pages(data))).lastrowid
            return {'id':ident}
        except Exception:
            if os.path.isfile(path):
                os.remove(path)
            raise

    def file(self, ident):
        row=self.library.connect().execute('SELECT * FROM books WHERE id=?',(int(ident),)).fetchone()
        if not row:
            raise ValueError('Book not found')
        path=os.path.realpath(os.path.join(self.library.dir,'books',row['filename']))
        root=os.path.realpath(os.path.join(self.library.dir,'books'))
        if os.path.commonpath([root,path])!=root or not os.path.isfile(path):
            raise ValueError('PDF file is missing')
        return path

    def update(self, ident, body):
        changes = {}
        if 'page' in body:
            changes.update(page=self._page(body['page']), opened_at=int(time.time()))
        if 'pages' in body:
            changes['pages'] = self._page(body['pages']) if body['pages'] else None
        if 'title' in body:
            changes['title'] = str(body['title']).strip()[:250]
            if not changes['title']:
                raise ValueError('Give the book a title')
        if 'author' in body:
            changes['author'] = str(body['author']).strip()[:250]
        if body.get('status') in ('reading', 'finished'):
            changes['status'] = body['status']
        if not changes:
            raise ValueError('Nothing to change')
        with self.library._write_lock, self.library.connect() as db:
            if not db.execute('UPDATE books SET %s WHERE id=?' % ', '.join(k + '=?' for k in changes),
                              [*changes.values(), int(ident)]).rowcount:
                raise ValueError('Book not found')
        return {'saved': True}
