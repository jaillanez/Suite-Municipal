-- Tablas de suite-tarjeta que lee el pase (copiadas tal cual de su esquema, rama produccion
-- 0aa9371, con pg_dump --schema-only). Solo para pruebas: arma una «copia» vacía de suite-tarjeta.
CREATE TABLE public.calle (
    id uuid NOT NULL,
    nombre_canonico character varying(200) NOT NULL,
    nombre_normalizado character varying(200) NOT NULL,
    tipo_via character varying(20) DEFAULT 'CALLE'::character varying NOT NULL,
    cardinal character varying(10) DEFAULT 'SIN'::character varying NOT NULL,
    numero_min integer,
    numero_max integer,
    rango_aproximado boolean DEFAULT false NOT NULL,
    lat double precision,
    lon double precision,
    origen character varying(20) DEFAULT 'OSM'::character varying NOT NULL,
    creado_en timestamp with time zone NOT NULL,
    actualizado_en timestamp with time zone NOT NULL
);
CREATE TABLE public.config_texto (
    clave character varying(60) NOT NULL,
    valor text DEFAULT ''::text NOT NULL,
    actualizado_en timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.decreto (
    id uuid NOT NULL,
    id_habilitacion uuid NOT NULL,
    numero integer NOT NULL,
    anio integer NOT NULL,
    fecha date NOT NULL,
    firmante character varying(200) DEFAULT ''::character varying NOT NULL,
    texto text DEFAULT ''::text NOT NULL,
    texto_version character varying(40) DEFAULT ''::character varying NOT NULL,
    deja_sin_efecto_a uuid,
    emitido_por uuid,
    creado_en timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.habilitacion (
    id uuid NOT NULL,
    codigo_verificacion character varying(20) NOT NULL,
    estado character varying(30) DEFAULT 'provisoria'::character varying NOT NULL,
    id_solicitud uuid,
    id_comercio uuid,
    id_comercio_padron uuid,
    inscripcion character varying(40),
    nombre character varying(200) DEFAULT ''::character varying NOT NULL,
    rubro character varying(120) DEFAULT ''::character varying NOT NULL,
    domicilio character varying(300) DEFAULT ''::character varying NOT NULL,
    emitida_en date NOT NULL,
    vence_el date,
    prorrogas_usadas integer DEFAULT 0 NOT NULL,
    observaciones text DEFAULT ''::text NOT NULL,
    subsanar_hasta date,
    inspeccion_conforme boolean DEFAULT false NOT NULL,
    id_parada uuid,
    creado_en timestamp with time zone DEFAULT now() NOT NULL,
    actualizado_en timestamp with time zone DEFAULT now() NOT NULL,
    inspeccion_solicitada boolean DEFAULT false NOT NULL
);
CREATE TABLE public.habilitacion_evento (
    id uuid NOT NULL,
    id_habilitacion uuid NOT NULL,
    estado_anterior character varying(30),
    estado_nuevo character varying(30) NOT NULL,
    actor uuid,
    actor_rol character varying(30) DEFAULT ''::character varying NOT NULL,
    motivo text DEFAULT ''::text NOT NULL,
    creado_en timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.parada_ruta (
    id uuid NOT NULL,
    id_ruta uuid NOT NULL,
    orden integer NOT NULL,
    id_comercio uuid,
    id_comercio_padron uuid,
    inscripcion character varying(40),
    nombre character varying(200) DEFAULT ''::character varying NOT NULL,
    domicilio character varying(300) DEFAULT ''::character varying NOT NULL,
    calle character varying(200) DEFAULT ''::character varying NOT NULL,
    numero integer,
    cardinal character varying(10) DEFAULT 'SIN'::character varying NOT NULL,
    lat double precision,
    lon double precision,
    "precision" character varying(20) DEFAULT 'sin_resolver'::character varying NOT NULL,
    resultado character varying(20),
    id_relevamiento uuid,
    marcada_en timestamp with time zone,
    id_reclamo uuid,
    motivo text DEFAULT ''::text NOT NULL,
    id_habilitacion uuid,
    id_prospecto uuid
);
CREATE TABLE public.parametro (
    clave character varying(60) NOT NULL,
    valor integer NOT NULL
);
CREATE TABLE public.persona (
    id uuid NOT NULL,
    dni_hash character varying(64) NOT NULL,
    dni_cifrado text NOT NULL,
    cuil_hash character varying(64),
    cuil_cifrado text,
    apellido character varying(120) NOT NULL,
    nombre character varying(120) NOT NULL,
    celular character varying(20),
    email character varying(255),
    celular_verificado boolean NOT NULL,
    email_verificado boolean NOT NULL,
    estado_identidad character varying(20) NOT NULL,
    metodo_verificacion character varying(20),
    fecha_alta timestamp with time zone NOT NULL,
    perfiles jsonb NOT NULL,
    fecha_nacimiento date NOT NULL,
    nomenclatura character varying(13) DEFAULT ''::character varying NOT NULL,
    genero character varying(20) DEFAULT ''::character varying NOT NULL
);
CREATE TABLE public.relevamiento (
    id uuid NOT NULL,
    clave_idempotencia character varying(80) NOT NULL,
    id_comercio_padron uuid,
    inscripcion character varying(40),
    id_inspector uuid NOT NULL,
    fecha_visita timestamp with time zone NOT NULL,
    lat double precision,
    lon double precision,
    datos jsonb DEFAULT '{}'::jsonb NOT NULL,
    firma_estado character varying(20) NOT NULL,
    firma_texto text DEFAULT ''::text NOT NULL,
    firma_texto_version character varying(40) DEFAULT ''::character varying NOT NULL,
    firma_imagen_ref text,
    firmante_nombre character varying(200) DEFAULT ''::character varying NOT NULL,
    firmante_dni character varying(20) DEFAULT ''::character varying NOT NULL,
    firma_motivo text DEFAULT ''::text NOT NULL,
    firmado_en timestamp with time zone,
    creado_en timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.requisito_rubro (
    id uuid NOT NULL,
    rubro character varying(120) NOT NULL,
    tipo character varying(20) DEFAULT 'documento'::character varying NOT NULL,
    texto character varying(300) NOT NULL,
    activo boolean DEFAULT true NOT NULL,
    creado_en timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.solicitud (
    id uuid NOT NULL,
    codigo character varying(20) NOT NULL,
    estado character varying(30) DEFAULT 'recibida'::character varying NOT NULL,
    origen character varying(10) DEFAULT 'web'::character varying NOT NULL,
    propietario_nombre character varying(120) DEFAULT ''::character varying NOT NULL,
    propietario_apellido character varying(120) DEFAULT ''::character varying NOT NULL,
    dni character varying(20) DEFAULT ''::character varying NOT NULL,
    nombre_fantasia character varying(200) DEFAULT ''::character varying NOT NULL,
    razon_social character varying(200) DEFAULT ''::character varying NOT NULL,
    calle character varying(200) DEFAULT ''::character varying NOT NULL,
    cardinal character varying(10) DEFAULT 'SIN'::character varying NOT NULL,
    numero character varying(20) DEFAULT ''::character varying NOT NULL,
    nomenclatura_catastral character varying(20) DEFAULT ''::character varying NOT NULL,
    rubro character varying(120) DEFAULT ''::character varying NOT NULL,
    telefono character varying(40) DEFAULT ''::character varying NOT NULL,
    email character varying(255) DEFAULT ''::character varying NOT NULL,
    id_comercio uuid,
    tomada_por uuid,
    tomada_en timestamp with time zone,
    falta_detalle text DEFAULT ''::text NOT NULL,
    creado_en timestamp with time zone DEFAULT now() NOT NULL,
    actualizado_en timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.solicitud_documento (
    id uuid NOT NULL,
    id_solicitud uuid NOT NULL,
    tipo character varying(120) DEFAULT ''::character varying NOT NULL,
    nombre_archivo character varying(255) DEFAULT ''::character varying NOT NULL,
    url text DEFAULT ''::text NOT NULL,
    subido_en timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.solicitud_evento (
    id uuid NOT NULL,
    id_solicitud uuid NOT NULL,
    estado_anterior character varying(30),
    estado_nuevo character varying(30) NOT NULL,
    actor uuid,
    actor_rol character varying(30) DEFAULT ''::character varying NOT NULL,
    motivo text DEFAULT ''::text NOT NULL,
    creado_en timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.tipo_documento (
    id uuid NOT NULL,
    nombre character varying(200) NOT NULL,
    descripcion character varying(300) DEFAULT ''::character varying NOT NULL,
    orden integer DEFAULT 0 NOT NULL,
    obligatorio boolean DEFAULT false NOT NULL,
    activo boolean DEFAULT true NOT NULL,
    creado_en timestamp with time zone DEFAULT now() NOT NULL
);
ALTER TABLE ONLY public.calle
    ADD CONSTRAINT calle_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.config_texto
    ADD CONSTRAINT config_texto_pkey PRIMARY KEY (clave);
ALTER TABLE ONLY public.decreto
    ADD CONSTRAINT decreto_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.habilitacion_evento
    ADD CONSTRAINT habilitacion_evento_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.habilitacion
    ADD CONSTRAINT habilitacion_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.parada_ruta
    ADD CONSTRAINT parada_ruta_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.parametro
    ADD CONSTRAINT parametro_pkey PRIMARY KEY (clave);
ALTER TABLE ONLY public.persona
    ADD CONSTRAINT persona_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.relevamiento
    ADD CONSTRAINT relevamiento_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.requisito_rubro
    ADD CONSTRAINT requisito_rubro_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.solicitud_documento
    ADD CONSTRAINT solicitud_documento_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.solicitud_evento
    ADD CONSTRAINT solicitud_evento_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.solicitud
    ADD CONSTRAINT solicitud_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.tipo_documento
    ADD CONSTRAINT tipo_documento_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.calle
    ADD CONSTRAINT uq_calle_nombre_cardinal UNIQUE (nombre_normalizado, cardinal);
ALTER TABLE ONLY public.decreto
    ADD CONSTRAINT uq_decreto_anio_numero UNIQUE (anio, numero);
CREATE INDEX ix_calle_nombre_canonico ON public.calle USING btree (nombre_canonico);
CREATE INDEX ix_decreto_anio ON public.decreto USING btree (anio);
CREATE INDEX ix_decreto_hab ON public.decreto USING btree (id_habilitacion);
CREATE UNIQUE INDEX ix_habilitacion_codigo ON public.habilitacion USING btree (codigo_verificacion);
CREATE INDEX ix_habilitacion_emitida ON public.habilitacion USING btree (emitida_en);
CREATE INDEX ix_habilitacion_estado ON public.habilitacion USING btree (estado);
CREATE INDEX ix_habilitacion_evento_hab ON public.habilitacion_evento USING btree (id_habilitacion);
CREATE INDEX ix_habilitacion_inscripcion ON public.habilitacion USING btree (inscripcion);
CREATE INDEX ix_habilitacion_vence ON public.habilitacion USING btree (vence_el);
CREATE INDEX ix_parada_ruta_id_prospecto ON public.parada_ruta USING btree (id_prospecto);
CREATE INDEX ix_parada_ruta_ruta ON public.parada_ruta USING btree (id_ruta);
CREATE UNIQUE INDEX ix_persona_cuil_hash ON public.persona USING btree (cuil_hash);
CREATE UNIQUE INDEX ix_persona_dni_hash ON public.persona USING btree (dni_hash);
CREATE UNIQUE INDEX ix_relevamiento_clave ON public.relevamiento USING btree (clave_idempotencia);
CREATE INDEX ix_relevamiento_comercio ON public.relevamiento USING btree (id_comercio_padron);
CREATE INDEX ix_relevamiento_inscripcion ON public.relevamiento USING btree (inscripcion);
CREATE INDEX ix_relevamiento_inspector ON public.relevamiento USING btree (id_inspector);
CREATE INDEX ix_requisito_rubro_activo ON public.requisito_rubro USING btree (activo);
CREATE INDEX ix_requisito_rubro_rubro ON public.requisito_rubro USING btree (rubro);
CREATE UNIQUE INDEX ix_solicitud_codigo ON public.solicitud USING btree (codigo);
CREATE INDEX ix_solicitud_creado_en ON public.solicitud USING btree (creado_en);
CREATE INDEX ix_solicitud_documento_solicitud ON public.solicitud_documento USING btree (id_solicitud);
CREATE INDEX ix_solicitud_estado ON public.solicitud USING btree (estado);
CREATE INDEX ix_solicitud_evento_creado_en ON public.solicitud_evento USING btree (creado_en);
CREATE INDEX ix_solicitud_evento_solicitud ON public.solicitud_evento USING btree (id_solicitud);
CREATE INDEX ix_solicitud_tomada_por ON public.solicitud USING btree (tomada_por);
CREATE INDEX ix_tipo_documento_activo ON public.tipo_documento USING btree (activo);
CREATE INDEX ix_tipo_documento_orden ON public.tipo_documento USING btree (orden);
