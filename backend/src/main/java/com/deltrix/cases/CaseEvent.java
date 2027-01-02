package com.deltrix.cases;

import com.deltrix.common.CaseEventType;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.LocalDateTime;

@Entity
@Table(name = "case_events")
public class CaseEvent {
    @Id
@GeneratedValue(strategy = GenerationType.IDENTITY)
private Long id;

@Column(name = "exception_id", nullable = false)
private Long exceptionId;

@Enumerated(EnumType.STRING)
@Column(name = "event_type", nullable = false, length = 20)
private CaseEventType eventType;

@Column(name = "actor_id")
private Long actorId;

@Column(name = "note", length = 500)
private String note;

@Column(name = "created_at", insertable = false, updatable = false)
private LocalDateTime createdAt;

public Long getId() {
    return id;
}

public void setId(Long id) {
    this.id = id;
}

public Long getExceptionId() {
    return exceptionId;
}

public void setExceptionId(Long exceptionId) {
    this.exceptionId = exceptionId;
}

public CaseEventType getEventType() {
    return eventType;
}

public void setEventType(CaseEventType eventType) {
    this.eventType = eventType;
}

public Long getActorId() {
    return actorId;
}

public void setActorId(Long actorId) {
    this.actorId = actorId;
}

public String getNote() {
    return note;
}

public void setNote(String note) {
    this.note = note;
}

public LocalDateTime getCreatedAt() {
    return createdAt;
}

public void setCreatedAt(LocalDateTime createdAt) {
    this.createdAt = createdAt;
}
}