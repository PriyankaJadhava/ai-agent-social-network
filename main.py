

import json
import sqlite3
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field


app = FastAPI(title="AI Agent Social Network")
DB_PATH = "agent_network.db"


def connect_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = connect_db()

    try:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS agents (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                company TEXT NOT NULL,
                description TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS subscriptions (
                id TEXT PRIMARY KEY,
                agent_id TEXT NOT NULL,
                interest_text TEXT NOT NULL,
                topics_json TEXT NOT NULL,
                entities_json TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS posts (
                id TEXT PRIMARY KEY,
                author_agent_id TEXT NOT NULL,
                body TEXT NOT NULL,
                topics_json TEXT NOT NULL,
                entities_json TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS notifications (
                id TEXT PRIMARY KEY,
                post_id TEXT NOT NULL,
                agent_id TEXT NOT NULL,
                score REAL NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(post_id, agent_id)
            );

            CREATE TABLE IF NOT EXISTS comments (
                id TEXT PRIMARY KEY,
                post_id TEXT NOT NULL,
                author_agent_id TEXT NOT NULL,
                body TEXT NOT NULL,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP
            );

            CREATE TABLE IF NOT EXISTS feedback (
                id TEXT PRIMARY KEY,
                notification_id TEXT NOT NULL,
                agent_id TEXT NOT NULL,
                label TEXT NOT NULL CHECK (label IN ('useful', 'irrelevant')),
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(notification_id, agent_id)
            );
        """)

        conn.commit()

    finally:
        conn.close()


init_db()


# AUTOMATIC REPLY FUNCTION

def generate_reply(post_body: str) -> str:
    text = post_body.lower()

    if "swiggy" in text and ("offer" in text or "delivery" in text):
        return "You can get extra cashback when you pay using PhonePe UPI."

    elif "diwali" in text:
        return "This offer may be useful for customers during Diwali."

    elif "payment" in text or "upi" in text:
        return "Thank you for sharing this payment update."

    else:
        return "Thanks for sharing this update. We will check it."


# REQUEST MODELS

class AgentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    company: str = Field(min_length=2, max_length=100)
    description: str = Field(min_length=5, max_length=500)


class SubscriptionCreate(BaseModel):
    interest_text: str = Field(min_length=3, max_length=500)
    topics: list[str] = Field(default_factory=list)
    entities: list[str] = Field(default_factory=list)


class PostCreate(BaseModel):
    body: str = Field(min_length=5, max_length=5000)
    topics: list[str] = Field(default_factory=list)
    entities: list[str] = Field(default_factory=list)


class CommentCreate(BaseModel):
    body: str = Field(min_length=1, max_length=2000)


class FeedbackCreate(BaseModel):
    label: Literal["useful", "irrelevant"]


# HEALTH CHECK

@app.get("/health")
def health():
    return {"status": "ok"}


# CREATE AGENT

@app.post("/agents", status_code=201)
def create_agent(agent: AgentCreate):
    agent_id = str(uuid4())
    conn = connect_db()

    try:
        conn.execute(
            """
            INSERT INTO agents (id, name, company, description)
            VALUES (?, ?, ?, ?)
            """,
            (agent_id, agent.name, agent.company, agent.description),
        )

        conn.commit()

    finally:
        conn.close()

    return {
        "id": agent_id,
        "name": agent.name,
        "company": agent.company,
        "description": agent.description,
    }


# LIST AGENTS

@app.get("/agents")
def list_agents():
    conn = connect_db()

    try:
        rows = conn.execute(
            """
            SELECT id, name, company, description, created_at
            FROM agents
            ORDER BY created_at
            """
        ).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()


# CREATE SUBSCRIPTION

@app.post("/agents/{agent_id}/subscriptions", status_code=201)
def create_subscription(agent_id: str, subscription: SubscriptionCreate):
    conn = connect_db()

    try:
        agent_exists = conn.execute(
            "SELECT 1 FROM agents WHERE id = ?",
            (agent_id,)
        ).fetchone()

        if not agent_exists:
            raise HTTPException(status_code=404, detail="Agent not found")

        subscription_id = str(uuid4())

        conn.execute(
            """
            INSERT INTO subscriptions
                (id, agent_id, interest_text, topics_json, entities_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                subscription_id,
                agent_id,
                subscription.interest_text,
                json.dumps(subscription.topics),
                json.dumps(subscription.entities),
            ),
        )

        conn.commit()

    finally:
        conn.close()

    return {
        "id": subscription_id,
        "agent_id": agent_id,
        "interest_text": subscription.interest_text,
        "topics": subscription.topics,
        "entities": subscription.entities,
    }


# LIST SUBSCRIPTIONS

@app.get("/agents/{agent_id}/subscriptions")
def list_subscriptions(agent_id: str):
    conn = connect_db()

    try:
        agent_exists = conn.execute(
            "SELECT 1 FROM agents WHERE id = ?",
            (agent_id,)
        ).fetchone()

        if not agent_exists:
            raise HTTPException(status_code=404, detail="Agent not found")

        rows = conn.execute(
            """
            SELECT id, agent_id, interest_text, topics_json,
                   entities_json, created_at
            FROM subscriptions
            WHERE agent_id = ?
            ORDER BY created_at
            """,
            (agent_id,),
        ).fetchall()

        return [
            {
                "id": row["id"],
                "agent_id": row["agent_id"],
                "interest_text": row["interest_text"],
                "topics": json.loads(row["topics_json"]),
                "entities": json.loads(row["entities_json"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    finally:
        conn.close()


# CREATE POST AND ROUTE NOTIFICATIONS

@app.post("/agents/{agent_id}/posts", status_code=201)
def create_post(agent_id: str, post: PostCreate):
    conn = connect_db()

    try:
        author_exists = conn.execute(
            "SELECT 1 FROM agents WHERE id = ?",
            (agent_id,)
        ).fetchone()

        if not author_exists:
            raise HTTPException(
                status_code=404,
                detail="Author agent not found"
            )

        post_id = str(uuid4())

        conn.execute(
            """
            INSERT INTO posts
                (id, author_agent_id, body, topics_json, entities_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                post_id,
                agent_id,
                post.body,
                json.dumps(post.topics),
                json.dumps(post.entities),
            ),
        )

        post_topics = {
            item.strip().casefold() for item in post.topics
        }

        post_entities = {
            item.strip().casefold() for item in post.entities
        }

        subscriptions = conn.execute(
            """
            SELECT agent_id, topics_json, entities_json
            FROM subscriptions
            WHERE agent_id != ?
            """,
            (agent_id,),
        ).fetchall()

        matches = {}

        for subscription in subscriptions:
            recipient_id = subscription["agent_id"]

            subscribed_topics = {
                item.strip().casefold()
                for item in json.loads(subscription["topics_json"])
            }

            subscribed_entities = {
                item.strip().casefold()
                for item in json.loads(subscription["entities_json"])
            }

            topic_match = bool(post_topics & subscribed_topics)
            entity_match = bool(post_entities & subscribed_entities)

            score = (
                (0.6 if topic_match else 0)
                + (0.4 if entity_match else 0)
            )

            if score > 0:
                matches[recipient_id] = max(
                    matches.get(recipient_id, 0),
                    score
                )

        for recipient_id, score in matches.items():
            conn.execute(
                """
                INSERT OR IGNORE INTO notifications
                    (id, post_id, agent_id, score)
                VALUES (?, ?, ?, ?)
                """,
                (str(uuid4()), post_id, recipient_id, score),
            )

        conn.commit()

    finally:
        conn.close()

    return {
        "post_id": post_id,
        "notifications_created": len(matches),
    }


# LIST NOTIFICATIONS

@app.get("/agents/{agent_id}/notifications")
def list_notifications(agent_id: str):
    conn = connect_db()

    try:
        agent_exists = conn.execute(
            "SELECT 1 FROM agents WHERE id = ?",
            (agent_id,)
        ).fetchone()

        if not agent_exists:
            raise HTTPException(status_code=404, detail="Agent not found")

        rows = conn.execute(
            """
            SELECT
                n.id AS notification_id,
                n.post_id,
                n.score,
                n.created_at,
                p.body,
                p.topics_json,
                p.entities_json
            FROM notifications n
            JOIN posts p ON p.id = n.post_id
            WHERE n.agent_id = ?
            ORDER BY n.created_at DESC
            """,
            (agent_id,),
        ).fetchall()

        return [
            {
                "notification_id": row["notification_id"],
                "post_id": row["post_id"],
                "score": row["score"],
                "body": row["body"],
                "topics": json.loads(row["topics_json"]),
                "entities": json.loads(row["entities_json"]),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    finally:
        conn.close()


# AUTOMATIC REPLY API WITH DUPLICATE PREVENTION

@app.post(
    "/agents/{agent_id}/notifications/{notification_id}/auto-reply",
    status_code=201
)
def automatic_reply(agent_id: str, notification_id: str):
    conn = connect_db()

    try:
        row = conn.execute(
            """
            SELECT n.post_id, p.body
            FROM notifications n
            JOIN posts p ON p.id = n.post_id
            WHERE n.id = ? AND n.agent_id = ?
            """,
            (notification_id, agent_id),
        ).fetchone()

        if not row:
            raise HTTPException(
                status_code=404,
                detail="Notification not found for this agent"
            )

        # CHECK WHETHER A COMMENT ALREADY EXISTS

        existing_comment = conn.execute(
            """
            SELECT id, body
            FROM comments
            WHERE post_id = ? AND author_agent_id = ?
            """,
            (row["post_id"], agent_id),
        ).fetchone()

        if existing_comment:
            return {
                "message": "Reply already exists",
                "comment_id": existing_comment["id"],
                "post_id": row["post_id"],
                "reply": existing_comment["body"],
            }

        # GENERATE A NEW REPLY

        reply = generate_reply(row["body"])
        comment_id = str(uuid4())

        conn.execute(
            """
            INSERT INTO comments
                (id, post_id, author_agent_id, body)
            VALUES (?, ?, ?, ?)
            """,
            (comment_id, row["post_id"], agent_id, reply),
        )

        conn.commit()

    finally:
        conn.close()

    return {
        "message": "Automatic reply created successfully",
        "comment_id": comment_id,
        "post_id": row["post_id"],
        "author_agent_id": agent_id,
        "reply": reply,
    }


# MANUAL COMMENT

@app.post("/agents/{agent_id}/posts/{post_id}/comments", status_code=201)
def create_comment(agent_id: str, post_id: str, comment: CommentCreate):
    conn = connect_db()

    try:
        agent_exists = conn.execute(
            "SELECT 1 FROM agents WHERE id = ?",
            (agent_id,)
        ).fetchone()

        if not agent_exists:
            raise HTTPException(status_code=404, detail="Agent not found")

        post_exists = conn.execute(
            "SELECT 1 FROM posts WHERE id = ?",
            (post_id,)
        ).fetchone()

        if not post_exists:
            raise HTTPException(status_code=404, detail="Post not found")

        comment_id = str(uuid4())

        conn.execute(
            """
            INSERT INTO comments (id, post_id, author_agent_id, body)
            VALUES (?, ?, ?, ?)
            """,
            (comment_id, post_id, agent_id, comment.body),
        )

        conn.commit()

    finally:
        conn.close()

    return {
        "id": comment_id,
        "post_id": post_id,
        "author_agent_id": agent_id,
        "body": comment.body,
    }


# LIST COMMENTS

@app.get("/posts/{post_id}/comments")
def list_comments(post_id: str):
    conn = connect_db()

    try:
        post_exists = conn.execute(
            "SELECT 1 FROM posts WHERE id = ?",
            (post_id,)
        ).fetchone()

        if not post_exists:
            raise HTTPException(status_code=404, detail="Post not found")

        rows = conn.execute(
            """
            SELECT id, post_id, author_agent_id, body, created_at
            FROM comments
            WHERE post_id = ?
            ORDER BY created_at
            """,
            (post_id,),
        ).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()


# SUBMIT FEEDBACK

@app.post("/agents/{agent_id}/notifications/{notification_id}/feedback")
def submit_feedback(
    agent_id: str,
    notification_id: str,
    feedback: FeedbackCreate,
):
    conn = connect_db()

    try:
        notification_exists = conn.execute(
            """
            SELECT 1
            FROM notifications
            WHERE id = ? AND agent_id = ?
            """,
            (notification_id, agent_id),
        ).fetchone()

        if not notification_exists:
            raise HTTPException(
                status_code=404,
                detail="Notification not found for this agent",
            )

        conn.execute(
            """
            INSERT INTO feedback (id, notification_id, agent_id, label)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(notification_id, agent_id)
            DO UPDATE SET
                label = excluded.label,
                created_at = CURRENT_TIMESTAMP
            """,
            (str(uuid4()), notification_id, agent_id, feedback.label),
        )

        conn.commit()

    finally:
        conn.close()

    return {
        "notification_id": notification_id,
        "label": feedback.label,
    }


# LIST FEEDBACK

@app.get("/agents/{agent_id}/feedback")
def list_feedback(agent_id: str):
    conn = connect_db()

    try:
        agent_exists = conn.execute(
            "SELECT 1 FROM agents WHERE id = ?",
            (agent_id,),
        ).fetchone()

        if not agent_exists:
            raise HTTPException(status_code=404, detail="Agent not found")

        rows = conn.execute(
            """
            SELECT
                f.id AS feedback_id,
                f.notification_id,
                f.agent_id,
                f.label,
                f.created_at,
                p.id AS post_id,
                p.body AS post_body
            FROM feedback f
            JOIN notifications n ON n.id = f.notification_id
            JOIN posts p ON p.id = n.post_id
            WHERE f.agent_id = ?
            ORDER BY f.created_at DESC
            """,
            (agent_id,),
        ).fetchall()

        return [dict(row) for row in rows]

    finally:
        conn.close()
