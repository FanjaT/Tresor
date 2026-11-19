
-- =========================================================
-- PROJET : GEST_COURRIER
-- TRESORERIE GENERALE D'ANTSIRABE
-- PostgreSQL 17
-- Base : optresor_db
-- =========================================================

BEGIN;

-- =========================================================
-- 1. TABLE SERVICE
-- =========================================================

CREATE TABLE service (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nom VARCHAR(150) NOT NULL UNIQUE,
    description TEXT,
    actif BOOLEAN NOT NULL DEFAULT TRUE
);

-- =========================================================
-- 2. TABLE UTILISATEUR
-- =========================================================

CREATE TABLE utilisateur (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    service_id BIGINT REFERENCES service(id)
        ON DELETE RESTRICT,

    username VARCHAR(50) NOT NULL UNIQUE,
    nom VARCHAR(100) NOT NULL,
    prenom VARCHAR(100),
    email VARCHAR(150) UNIQUE,

    -- Le mot de passe doit être haché par Django.
    password VARCHAR(255) NOT NULL,

    role VARCHAR(20) NOT NULL
        CHECK (role IN ('TRESORIER', 'ACCUEIL', 'AGENT')),

    actif BOOLEAN NOT NULL DEFAULT TRUE,

    date_creation TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- =========================================================
-- 3. TABLE NUMERO_SEQUENCE
-- Compteur commun par année pour tous les courriers.
-- =========================================================

CREATE TABLE numero_sequence (
    annee INTEGER PRIMARY KEY
        CHECK (annee BETWEEN 2000 AND 9999),

    dernier_numero BIGINT NOT NULL DEFAULT 0
        CHECK (dernier_numero >= 0)
);

-- =========================================================
-- 4. FONCTION GENERER_REFERENCE
-- Format : GC-2026-000001
-- =========================================================

CREATE OR REPLACE FUNCTION generer_reference(p_annee INTEGER)
RETURNS VARCHAR(30)
LANGUAGE plpgsql
AS $$
DECLARE
    v_numero BIGINT;
BEGIN
    INSERT INTO numero_sequence(annee, dernier_numero)
    VALUES (p_annee, 1)

    ON CONFLICT (annee)
    DO UPDATE SET
        dernier_numero =
            numero_sequence.dernier_numero + 1

    RETURNING dernier_numero INTO v_numero;

    RETURN 'GC-' || p_annee || '-' ||
           LPAD(v_numero::TEXT, 6, '0');
END;
$$;

-- =========================================================
-- 5. TABLE COURRIER
-- Enregistrement effectué par l'accueil.
-- =========================================================

CREATE TABLE courrier (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    reference VARCHAR(30) NOT NULL UNIQUE,

    type VARCHAR(15) NOT NULL
        CHECK (type IN ('ENTRANT', 'SORTANT', 'INTERNE')),

    objet VARCHAR(255) NOT NULL,
    description TEXT,

    date_courrier DATE,

    date_enregistrement TIMESTAMP NOT NULL
        DEFAULT CURRENT_TIMESTAMP,

    date_reception DATE,
    date_expedition DATE,

    priorite VARCHAR(15) NOT NULL DEFAULT 'NORMALE'
        CHECK (priorite IN ('FAIBLE', 'NORMALE', 'URGENTE')),

    statut VARCHAR(30) NOT NULL DEFAULT 'ENREGISTRE'
        CHECK (
            statut IN (
                'ENREGISTRE',
                'AFFECTE',
                'EN_COURS',
                'TRAITE',
                'EN_ATTENTE_CLOTURE',
                'CLOTURE',
                'ARCHIVE'
            )
        ),

    expediteur_externe VARCHAR(255),
    destinataire_externe VARCHAR(255),

    mode_expedition VARCHAR(100),

    service_id BIGINT REFERENCES service(id)
        ON DELETE RESTRICT,

    enregistre_par_id BIGINT NOT NULL
        REFERENCES utilisateur(id)
        ON DELETE RESTRICT,

    emplacement_actuel VARCHAR(255),

    date_modification TIMESTAMP NOT NULL
        DEFAULT CURRENT_TIMESTAMP,

    CHECK (
        date_expedition IS NULL
        OR date_reception IS NULL
        OR date_expedition >= date_reception
    )
);

-- =========================================================
-- 6. TABLE AFFECTATION
-- Affectation d'un courrier à un agent.
-- =========================================================

CREATE TABLE affectation (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    courrier_id BIGINT NOT NULL
        REFERENCES courrier(id)
        ON DELETE RESTRICT,

    agent_id BIGINT NOT NULL
        REFERENCES utilisateur(id)
        ON DELETE RESTRICT,

    affecte_par_id BIGINT NOT NULL
        REFERENCES utilisateur(id)
        ON DELETE RESTRICT,

    date_affectation TIMESTAMP NOT NULL
        DEFAULT CURRENT_TIMESTAMP,

    date_fin TIMESTAMP,

    observation TEXT,

    CHECK (
        date_fin IS NULL
        OR date_fin >= date_affectation
    )
);

-- Un seul responsable actif par courrier.
CREATE UNIQUE INDEX une_affectation_active_par_courrier
ON affectation(courrier_id)
WHERE date_fin IS NULL;

-- =========================================================
-- 7. TABLE TRANSMISSION
-- Transfert de courrier sous l'autorité du trésorier.
-- =========================================================

CREATE TABLE transmission (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    courrier_id BIGINT NOT NULL
        REFERENCES courrier(id)
        ON DELETE RESTRICT,

    expediteur_id BIGINT NOT NULL
        REFERENCES utilisateur(id)
        ON DELETE RESTRICT,

    destinataire_id BIGINT NOT NULL
        REFERENCES utilisateur(id)
        ON DELETE RESTRICT,

    date_transmission TIMESTAMP NOT NULL
        DEFAULT CURRENT_TIMESTAMP,

    date_reception TIMESTAMP,

    statut VARCHAR(20) NOT NULL DEFAULT 'EN_ATTENTE'
        CHECK (
            statut IN ('EN_ATTENTE', 'RECU', 'ANNULE')
        ),

    observation TEXT,

    CHECK (expediteur_id <> destinataire_id),

    CHECK (
        date_reception IS NULL
        OR date_reception >= date_transmission
    )
);

-- =========================================================
-- 8. TABLE HISTORIQUE
-- Traçabilité des actions sur les courriers.
-- =========================================================

CREATE TABLE historique (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    courrier_id BIGINT NOT NULL
        REFERENCES courrier(id)
        ON DELETE RESTRICT,

    utilisateur_id BIGINT NOT NULL
        REFERENCES utilisateur(id)
        ON DELETE RESTRICT,

    action VARCHAR(100) NOT NULL,

    ancienne_valeur TEXT,
    nouvelle_valeur TEXT,

    date_action TIMESTAMP NOT NULL
        DEFAULT CURRENT_TIMESTAMP
);

-- =========================================================
-- 9. TABLE DEMANDE_CLOTURE
-- =========================================================

CREATE TABLE demande_cloture (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    courrier_id BIGINT NOT NULL
        REFERENCES courrier(id)
        ON DELETE RESTRICT,

    demandeur_id BIGINT NOT NULL
        REFERENCES utilisateur(id)
        ON DELETE RESTRICT,

    valideur_id BIGINT
        REFERENCES utilisateur(id)
        ON DELETE RESTRICT,

    decision VARCHAR(20) NOT NULL DEFAULT 'EN_ATTENTE'
        CHECK (
            decision IN ('EN_ATTENTE', 'VALIDEE', 'REFUSEE')
        ),

    date_demande TIMESTAMP NOT NULL
        DEFAULT CURRENT_TIMESTAMP,

    date_decision TIMESTAMP,

    motif TEXT
);

-- Une seule demande en attente par courrier.
CREATE UNIQUE INDEX une_demande_en_attente
ON demande_cloture(courrier_id)
WHERE decision = 'EN_ATTENTE';

-- =========================================================
-- 10. TABLE ARCHIVE
-- =========================================================

CREATE TABLE archive (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    courrier_id BIGINT NOT NULL UNIQUE
        REFERENCES courrier(id)
        ON DELETE RESTRICT,

    reference_archive VARCHAR(100) UNIQUE,

    emplacement VARCHAR(255) NOT NULL,

    date_archivage DATE NOT NULL DEFAULT CURRENT_DATE,

    observation TEXT
);

-- =========================================================
-- 11. TABLE NOTIFICATION
-- =========================================================

CREATE TABLE notification (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,

    utilisateur_id BIGINT NOT NULL
        REFERENCES utilisateur(id)
        ON DELETE RESTRICT,

    courrier_id BIGINT
        REFERENCES courrier(id)
        ON DELETE RESTRICT,

    message TEXT NOT NULL,

    type VARCHAR(50),

    lue BOOLEAN NOT NULL DEFAULT FALSE,

    date_creation TIMESTAMP NOT NULL
        DEFAULT CURRENT_TIMESTAMP
);

-- =========================================================
-- 12. INDEX POUR LES RECHERCHES
-- =========================================================

CREATE INDEX idx_courrier_type
ON courrier(type);

CREATE INDEX idx_courrier_statut
ON courrier(statut);

CREATE INDEX idx_courrier_date
ON courrier(date_enregistrement);

CREATE INDEX idx_courrier_service
ON courrier(service_id);

CREATE INDEX idx_affectation_agent
ON affectation(agent_id);

CREATE INDEX idx_transmission_destinataire
ON transmission(destinataire_id);

CREATE INDEX idx_historique_courrier
ON historique(courrier_id);

CREATE INDEX idx_notification_utilisateur
ON notification(utilisateur_id);

CREATE INDEX idx_demande_cloture_courrier
ON demande_cloture(courrier_id);

-- =========================================================
-- 13. PROTECTION DES TRANSFERTS
-- Seul le rôle TRESORIER peut être expéditeur.
-- =========================================================

CREATE OR REPLACE FUNCTION verifier_droit_transmission()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_role VARCHAR(20);
    v_actif BOOLEAN;
BEGIN
    SELECT role, actif
    INTO v_role, v_actif
    FROM utilisateur
    WHERE id = NEW.expediteur_id;

    IF v_role IS NULL THEN
        RAISE EXCEPTION 'Expéditeur introuvable.';
    END IF;

    IF v_role <> 'TRESORIER' THEN
        RAISE EXCEPTION
            'Seul le Trésorier Général est autorisé à transférer un courrier.';
    END IF;

    IF v_actif = FALSE THEN
        RAISE EXCEPTION
            'Un utilisateur désactivé ne peut pas effectuer de transfert.';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_verifier_droit_transmission
BEFORE INSERT ON transmission
FOR EACH ROW
EXECUTE FUNCTION verifier_droit_transmission();


-- =========================================================
-- 14. PROTECTION DE L'ENREGISTREMENT DES COURRIERS
-- Seul l'accueil peut enregistrer un nouveau courrier.
-- =========================================================

CREATE OR REPLACE FUNCTION verifier_enregistrement_courrier()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_role VARCHAR(20);
    v_actif BOOLEAN;
BEGIN
    SELECT role, actif
    INTO v_role, v_actif
    FROM utilisateur
    WHERE id = NEW.enregistre_par_id;

    IF v_role IS DISTINCT FROM 'ACCUEIL' THEN
        RAISE EXCEPTION
            'Seul le personnel de l''accueil peut enregistrer un courrier.';
    END IF;

    IF v_actif = FALSE THEN
        RAISE EXCEPTION
            'Un utilisateur désactivé ne peut pas enregistrer de courrier.';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_verifier_enregistrement_courrier
BEFORE INSERT ON courrier
FOR EACH ROW
EXECUTE FUNCTION verifier_enregistrement_courrier();


-- =========================================================
-- 15. PROTECTION DES AFFECTATIONS
-- Seul le trésorier affecte les courriers aux agents.
-- =========================================================

CREATE OR REPLACE FUNCTION verifier_droit_affectation()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
DECLARE
    v_role_affecteur VARCHAR(20);
    v_actif_affecteur BOOLEAN;

    v_role_agent VARCHAR(20);
    v_actif_agent BOOLEAN;
BEGIN
    -- Verification du responsable de l'affectation
    SELECT role, actif
    INTO v_role_affecteur, v_actif_affecteur
    FROM utilisateur
    WHERE id = NEW.affecte_par_id;

    IF v_role_affecteur IS DISTINCT FROM 'TRESORIER' THEN
        RAISE EXCEPTION
            'Seul le Tresorier General peut affecter un courrier.';
    END IF;

    IF v_actif_affecteur = FALSE THEN
        RAISE EXCEPTION
            'Le Tresorier desactive ne peut pas effectuer cette operation.';
    END IF;

    -- Verification de l'agent destinataire
    SELECT role, actif
    INTO v_role_agent, v_actif_agent
    FROM utilisateur
    WHERE id = NEW.agent_id;

    IF v_role_agent IS DISTINCT FROM 'AGENT' THEN
        RAISE EXCEPTION
            'Le destinataire doit avoir le role AGENT.';
    END IF;

    IF v_actif_agent = FALSE THEN
       RAISE EXCEPTION
            'Impossible d''affecter un courrier a un agent desactive.';
    END IF;

    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_verifier_droit_affectation
BEFORE INSERT ON affectation
FOR EACH ROW
EXECUTE FUNCTION verifier_droit_affectation();

-- =========================================================
-- FIN DU SCHEMA
-- =========================================================

COMMIT;
