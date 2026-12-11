--
-- PostgreSQL database dump
--

\restrict O2amgHMc2Oia5OKF2GEpHpn5VU2GT5njt6E3RTbkx2sSUaipYPDTaD3uuEMuBcd

-- Dumped from database version 17.11
-- Dumped by pg_dump version 17.11

SET statement_timeout = 0;
SET lock_timeout = 0;
SET idle_in_transaction_session_timeout = 0;
SET transaction_timeout = 0;
SET client_encoding = 'UTF8';
SET standard_conforming_strings = on;
SELECT pg_catalog.set_config('search_path', '', false);
SET check_function_bodies = false;
SET xmloption = content;
SET client_min_messages = warning;
SET row_security = off;

SET default_tablespace = '';

SET default_table_access_method = heap;

--
-- Name: admins; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.admins (
    admin_id text NOT NULL,
    token_hash text NOT NULL,
    label text,
    created_at timestamp with time zone NOT NULL,
    last_seen timestamp with time zone,
    org_id text NOT NULL
);


--
-- Name: alembic_version; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.alembic_version (
    version_num character varying(32) NOT NULL
);


--
-- Name: app_categories; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.app_categories (
    app_name text NOT NULL,
    category text NOT NULL,
    updated_at timestamp with time zone NOT NULL,
    updated_by text,
    org_id text NOT NULL,
    CONSTRAINT app_categories_category_check CHECK ((category = ANY (ARRAY['productive'::text, 'neutral'::text, 'distracting'::text])))
);


--
-- Name: devices; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.devices (
    device_id text NOT NULL,
    label text,
    created_at timestamp with time zone NOT NULL,
    last_seen timestamp with time zone,
    token_hash text NOT NULL,
    org_id text NOT NULL
);


--
-- Name: intervals; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.intervals (
    uuid text NOT NULL,
    device_id text NOT NULL,
    started_at timestamp with time zone NOT NULL,
    ended_at timestamp with time zone NOT NULL,
    app_name text NOT NULL,
    exe_path text,
    window_title text,
    domain text,
    active_seconds integer NOT NULL,
    idle_seconds integer NOT NULL,
    key_count integer DEFAULT 0 NOT NULL,
    mouse_count integer DEFAULT 0 NOT NULL,
    received_at timestamp with time zone NOT NULL,
    CONSTRAINT intervals_active_seconds_check CHECK ((active_seconds >= 0)),
    CONSTRAINT intervals_check CHECK ((ended_at >= started_at)),
    CONSTRAINT intervals_idle_seconds_check CHECK ((idle_seconds >= 0)),
    CONSTRAINT intervals_key_count_check CHECK ((key_count >= 0)),
    CONSTRAINT intervals_mouse_count_check CHECK ((mouse_count >= 0))
);


--
-- Name: categorised_intervals; Type: VIEW; Schema: public; Owner: -
--

CREATE VIEW public.categorised_intervals AS
 SELECT i.uuid,
    d.org_id,
    i.device_id,
    i.started_at,
    i.ended_at,
    i.app_name,
    i.exe_path,
    i.window_title,
    i.domain,
    i.active_seconds,
    i.idle_seconds,
    ac.category
   FROM ((public.intervals i
     JOIN public.devices d ON ((d.device_id = i.device_id)))
     LEFT JOIN public.app_categories ac ON (((ac.app_name = i.app_name) AND (ac.org_id = d.org_id))));


--
-- Name: enrollment_codes; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.enrollment_codes (
    code text NOT NULL,
    org_id text NOT NULL,
    created_at timestamp with time zone NOT NULL,
    created_by text,
    expires_at timestamp with time zone NOT NULL,
    max_uses integer,
    used integer DEFAULT 0 NOT NULL,
    revoked_at timestamp with time zone,
    CONSTRAINT enrollment_codes_max_uses_check CHECK (((max_uses IS NULL) OR (max_uses > 0))),
    CONSTRAINT enrollment_codes_used_check CHECK ((used >= 0))
);


--
-- Name: organisations; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.organisations (
    org_id text NOT NULL,
    name text NOT NULL,
    created_at timestamp with time zone NOT NULL
);


--
-- Name: screenshot_segments; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.screenshot_segments (
    uuid text NOT NULL,
    device_id text NOT NULL,
    started_at timestamp with time zone NOT NULL,
    ended_at timestamp with time zone NOT NULL,
    width integer NOT NULL,
    height integer NOT NULL,
    fps integer NOT NULL,
    frame_count integer NOT NULL,
    offsets_ms integer[] NOT NULL,
    size_bytes bigint NOT NULL,
    path text NOT NULL,
    received_at timestamp with time zone NOT NULL,
    CONSTRAINT screenshot_segments_check CHECK ((ended_at >= started_at)),
    CONSTRAINT screenshot_segments_fps_check CHECK ((fps > 0)),
    CONSTRAINT screenshot_segments_frame_count_check CHECK ((frame_count > 0)),
    CONSTRAINT screenshot_segments_height_check CHECK ((height > 0)),
    CONSTRAINT screenshot_segments_size_bytes_check CHECK ((size_bytes > 0)),
    CONSTRAINT screenshot_segments_width_check CHECK ((width > 0))
);


--
-- Name: screenshots; Type: TABLE; Schema: public; Owner: -
--

CREATE TABLE public.screenshots (
    uuid text NOT NULL,
    device_id text NOT NULL,
    taken_at timestamp with time zone NOT NULL,
    app_name text,
    window_title text,
    width integer NOT NULL,
    height integer NOT NULL,
    size_bytes bigint NOT NULL,
    path text NOT NULL,
    received_at timestamp with time zone NOT NULL,
    CONSTRAINT screenshots_height_check CHECK ((height > 0)),
    CONSTRAINT screenshots_size_bytes_check CHECK ((size_bytes > 0)),
    CONSTRAINT screenshots_width_check CHECK ((width > 0))
);


--
-- Name: admins admins_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.admins
    ADD CONSTRAINT admins_pkey PRIMARY KEY (admin_id);


--
-- Name: admins admins_token_hash_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.admins
    ADD CONSTRAINT admins_token_hash_key UNIQUE (token_hash);


--
-- Name: alembic_version alembic_version_pkc; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.alembic_version
    ADD CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num);


--
-- Name: app_categories app_categories_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.app_categories
    ADD CONSTRAINT app_categories_pkey PRIMARY KEY (org_id, app_name);


--
-- Name: devices devices_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.devices
    ADD CONSTRAINT devices_pkey PRIMARY KEY (device_id);


--
-- Name: devices devices_token_hash_key; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.devices
    ADD CONSTRAINT devices_token_hash_key UNIQUE (token_hash);


--
-- Name: enrollment_codes enrollment_codes_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrollment_codes
    ADD CONSTRAINT enrollment_codes_pkey PRIMARY KEY (code);


--
-- Name: intervals intervals_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.intervals
    ADD CONSTRAINT intervals_pkey PRIMARY KEY (uuid);


--
-- Name: organisations organisations_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.organisations
    ADD CONSTRAINT organisations_pkey PRIMARY KEY (org_id);


--
-- Name: screenshot_segments screenshot_segments_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.screenshot_segments
    ADD CONSTRAINT screenshot_segments_pkey PRIMARY KEY (uuid);


--
-- Name: screenshots screenshots_pkey; Type: CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.screenshots
    ADD CONSTRAINT screenshots_pkey PRIMARY KEY (uuid);


--
-- Name: idx_app_categories_category; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_app_categories_category ON public.app_categories USING btree (category);


--
-- Name: idx_devices_org; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_devices_org ON public.devices USING btree (org_id);


--
-- Name: idx_enrollment_org; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_enrollment_org ON public.enrollment_codes USING btree (org_id, created_at DESC);


--
-- Name: idx_intervals_app; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_intervals_app ON public.intervals USING btree (app_name);


--
-- Name: idx_intervals_device_time; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_intervals_device_time ON public.intervals USING btree (device_id, started_at DESC);


--
-- Name: idx_intervals_started; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_intervals_started ON public.intervals USING btree (started_at DESC);


--
-- Name: idx_screenshots_device_time; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_screenshots_device_time ON public.screenshots USING btree (device_id, taken_at DESC);


--
-- Name: idx_screenshots_taken; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_screenshots_taken ON public.screenshots USING btree (taken_at DESC);


--
-- Name: idx_segments_device_time; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_segments_device_time ON public.screenshot_segments USING btree (device_id, started_at DESC);


--
-- Name: idx_segments_span; Type: INDEX; Schema: public; Owner: -
--

CREATE INDEX idx_segments_span ON public.screenshot_segments USING btree (device_id, started_at, ended_at);


--
-- Name: admins admins_org_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.admins
    ADD CONSTRAINT admins_org_fk FOREIGN KEY (org_id) REFERENCES public.organisations(org_id) ON DELETE CASCADE;


--
-- Name: app_categories app_categories_org_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.app_categories
    ADD CONSTRAINT app_categories_org_fk FOREIGN KEY (org_id) REFERENCES public.organisations(org_id) ON DELETE CASCADE;


--
-- Name: devices devices_org_fk; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.devices
    ADD CONSTRAINT devices_org_fk FOREIGN KEY (org_id) REFERENCES public.organisations(org_id) ON DELETE CASCADE;


--
-- Name: enrollment_codes enrollment_codes_org_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.enrollment_codes
    ADD CONSTRAINT enrollment_codes_org_id_fkey FOREIGN KEY (org_id) REFERENCES public.organisations(org_id) ON DELETE CASCADE;


--
-- Name: intervals intervals_device_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.intervals
    ADD CONSTRAINT intervals_device_id_fkey FOREIGN KEY (device_id) REFERENCES public.devices(device_id) ON DELETE CASCADE;


--
-- Name: screenshot_segments screenshot_segments_device_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.screenshot_segments
    ADD CONSTRAINT screenshot_segments_device_id_fkey FOREIGN KEY (device_id) REFERENCES public.devices(device_id) ON DELETE CASCADE;


--
-- Name: screenshots screenshots_device_id_fkey; Type: FK CONSTRAINT; Schema: public; Owner: -
--

ALTER TABLE ONLY public.screenshots
    ADD CONSTRAINT screenshots_device_id_fkey FOREIGN KEY (device_id) REFERENCES public.devices(device_id) ON DELETE CASCADE;


--
-- PostgreSQL database dump complete
--

\unrestrict O2amgHMc2Oia5OKF2GEpHpn5VU2GT5njt6E3RTbkx2sSUaipYPDTaD3uuEMuBcd

