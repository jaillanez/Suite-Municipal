-- Tablas de suite-tarjeta que lee el pase (copiadas tal cual de su esquema, rama produccion
-- 30da9a9, migración zb6a9c4432b2, con pg_dump --schema-only y sin claves foráneas). Solo para
-- pruebas: arma una «copia» vacía de suite-tarjeta.
CREATE TABLE public.agente_municipal (
    id_persona uuid NOT NULL,
    rol character varying(30) NOT NULL,
    activo boolean DEFAULT true NOT NULL,
    credencial_codigo uuid,
    credencial_vence_en timestamp with time zone,
    credencial_revocada_en timestamp with time zone,
    credencial_foto_ref text
);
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
CREATE TABLE public.calle_variante (
    id uuid NOT NULL,
    id_calle uuid NOT NULL,
    variante_normalizada character varying(200) NOT NULL,
    variante_original text DEFAULT ''::text NOT NULL,
    origen character varying(20) DEFAULT 'REGLA'::character varying NOT NULL,
    confirmada_por character varying(80),
    confirmada_en timestamp with time zone,
    justificacion text DEFAULT ''::text NOT NULL,
    impacto integer DEFAULT 0 NOT NULL,
    creado_en timestamp with time zone NOT NULL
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
CREATE TABLE public.decreto_secuencia (
    anio integer NOT NULL,
    ultimo integer DEFAULT 0 NOT NULL
);
CREATE SEQUENCE public.decreto_secuencia_anio_seq
    AS integer
    START WITH 1
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.decreto_secuencia_anio_seq OWNED BY public.decreto_secuencia.anio;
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
CREATE TABLE public.item_checklist (
    id uuid NOT NULL,
    texto character varying(200) NOT NULL,
    orden integer DEFAULT 0 NOT NULL,
    activo boolean DEFAULT true NOT NULL,
    creado_en timestamp with time zone DEFAULT now() NOT NULL
);
CREATE TABLE public.padron_comercio (
    id uuid NOT NULL,
    inscripcion character varying(40) NOT NULL,
    cuit character varying(13),
    razon_social character varying(200) DEFAULT ''::character varying NOT NULL,
    nombre_titular character varying(200) DEFAULT ''::character varying NOT NULL,
    nombre_fantasia character varying(200) DEFAULT ''::character varying NOT NULL,
    rubro character varying(80) DEFAULT ''::character varying NOT NULL,
    domicilio_declarado text DEFAULT ''::text NOT NULL,
    domicilio_encontrado text DEFAULT ''::text NOT NULL,
    revisar_domicilio boolean DEFAULT false NOT NULL,
    telefono character varying(40) DEFAULT ''::character varying NOT NULL,
    localidad character varying(80) DEFAULT ''::character varying NOT NULL,
    lat double precision,
    lon double precision,
    id_prospecto character varying(64),
    id_comercio character varying(64),
    estado_cruce character varying(20) DEFAULT 'SIN_CRUZAR'::character varying NOT NULL,
    candidatos jsonb DEFAULT '[]'::jsonb NOT NULL,
    origen character varying(20) DEFAULT 'PADRON'::character varying NOT NULL,
    posible_nuevo boolean DEFAULT false NOT NULL,
    origen_por_campo jsonb DEFAULT '{}'::jsonb NOT NULL,
    creado_en timestamp with time zone NOT NULL,
    actualizado_en timestamp with time zone NOT NULL,
    instagram text DEFAULT ''::text NOT NULL,
    facebook text DEFAULT ''::text NOT NULL,
    web text DEFAULT ''::text NOT NULL,
    whatsapp character varying(40) DEFAULT ''::character varying NOT NULL,
    fotos jsonb DEFAULT '[]'::jsonb NOT NULL,
    notas jsonb DEFAULT '[]'::jsonb NOT NULL,
    historial jsonb DEFAULT '[]'::jsonb NOT NULL,
    nomenclatura_catastral character varying(12),
    nomenclatura_catastral_registrada_en date,
    CONSTRAINT ck_padron_comercio_nomenclatura_catastral_12_digitos CHECK (((nomenclatura_catastral IS NULL) OR ((nomenclatura_catastral)::text ~ '^[0-9]{12}$'::text)))
);
CREATE TABLE public.prospecto (
    id uuid NOT NULL,
    clave character varying(300) NOT NULL,
    nombre character varying(200) NOT NULL,
    rubro character varying(80) NOT NULL,
    direccion character varying(300) NOT NULL,
    localidad character varying(120) NOT NULL,
    lat double precision,
    lon double precision,
    telefono character varying(60) NOT NULL,
    whatsapp character varying(60) NOT NULL,
    horarios text NOT NULL,
    instagram text NOT NULL,
    facebook text NOT NULL,
    web text NOT NULL,
    promociones_bancarias text NOT NULL,
    origen_por_campo jsonb NOT NULL,
    fecha_relevamiento timestamp with time zone NOT NULL,
    nivel_completitud character varying(10) NOT NULL,
    resenas integer NOT NULL,
    cuit character varying(13),
    estado_padron character varying(20) NOT NULL,
    candidatos_padron jsonb NOT NULL,
    puntaje_cruce integer NOT NULL,
    estado_embudo character varying(20) NOT NULL,
    prioridad character varying(10) NOT NULL,
    proxima_accion text NOT NULL,
    historial jsonb NOT NULL,
    requiere_revision boolean NOT NULL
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
CREATE TABLE public.reclamo (
    id uuid NOT NULL,
    codigo character varying(20) NOT NULL,
    tipo character varying(10) NOT NULL,
    estado character varying(30) DEFAULT 'recibido'::character varying NOT NULL,
    reclamante_nombre character varying(200) DEFAULT ''::character varying NOT NULL,
    reclamante_telefono character varying(40) DEFAULT ''::character varying NOT NULL,
    reclamante_email character varying(255) DEFAULT ''::character varying NOT NULL,
    detalle text DEFAULT ''::text NOT NULL,
    id_comercio uuid,
    calle character varying(200) DEFAULT ''::character varying NOT NULL,
    cardinal character varying(10) DEFAULT 'SIN'::character varying NOT NULL,
    numero character varying(20) DEFAULT ''::character varying NOT NULL,
    referencia character varying(300) DEFAULT ''::character varying NOT NULL,
    lat double precision,
    lon double precision,
    foto_url text DEFAULT ''::text NOT NULL,
    tomada_por uuid,
    tomada_en timestamp with time zone,
    id_parada uuid,
    creado_en timestamp with time zone DEFAULT now() NOT NULL,
    actualizado_en timestamp with time zone DEFAULT now() NOT NULL,
    canal character varying(20) DEFAULT 'web'::character varying NOT NULL,
    area_id uuid,
    datos_categoria jsonb DEFAULT '{}'::jsonb NOT NULL,
    expediente character varying(80) DEFAULT ''::character varying NOT NULL,
    numero_seguimiento bigint,
    clave_consulta_cifrada text
);
CREATE SEQUENCE public.reclamo_numero_seguimiento_seq
    START WITH 11100
    INCREMENT BY 1
    NO MINVALUE
    NO MAXVALUE
    CACHE 1;
ALTER SEQUENCE public.reclamo_numero_seguimiento_seq OWNED BY public.reclamo.numero_seguimiento;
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
CREATE TABLE public.relevamiento_foto (
    id uuid NOT NULL,
    clave_relevamiento character varying(80) NOT NULL,
    tipo character varying(20) NOT NULL,
    url text NOT NULL,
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
CREATE TABLE public.ruta (
    id uuid NOT NULL,
    fecha date NOT NULL,
    id_inspector uuid,
    estado character varying(20) DEFAULT 'planificada'::character varying NOT NULL,
    creado_por uuid NOT NULL,
    creado_en timestamp with time zone DEFAULT now() NOT NULL,
    cerrada_en timestamp with time zone,
    resumen jsonb,
    nombre character varying(160) NOT NULL,
    tipo character varying(20) DEFAULT 'habilitacion'::character varying NOT NULL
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
ALTER TABLE ONLY public.decreto_secuencia ALTER COLUMN anio SET DEFAULT nextval('public.decreto_secuencia_anio_seq'::regclass);
ALTER TABLE ONLY public.reclamo ALTER COLUMN numero_seguimiento SET DEFAULT nextval('public.reclamo_numero_seguimiento_seq'::regclass);
ALTER TABLE ONLY public.agente_municipal
    ADD CONSTRAINT agente_municipal_pkey PRIMARY KEY (id_persona);
ALTER TABLE ONLY public.calle
    ADD CONSTRAINT calle_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.calle_variante
    ADD CONSTRAINT calle_variante_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.config_texto
    ADD CONSTRAINT config_texto_pkey PRIMARY KEY (clave);
ALTER TABLE ONLY public.decreto
    ADD CONSTRAINT decreto_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.decreto_secuencia
    ADD CONSTRAINT decreto_secuencia_pkey PRIMARY KEY (anio);
ALTER TABLE ONLY public.habilitacion_evento
    ADD CONSTRAINT habilitacion_evento_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.habilitacion
    ADD CONSTRAINT habilitacion_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.item_checklist
    ADD CONSTRAINT item_checklist_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.padron_comercio
    ADD CONSTRAINT padron_comercio_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.parada_ruta
    ADD CONSTRAINT parada_ruta_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.parametro
    ADD CONSTRAINT parametro_pkey PRIMARY KEY (clave);
ALTER TABLE ONLY public.persona
    ADD CONSTRAINT persona_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.reclamo
    ADD CONSTRAINT reclamo_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.relevamiento_foto
    ADD CONSTRAINT relevamiento_foto_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.relevamiento
    ADD CONSTRAINT relevamiento_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.requisito_rubro
    ADD CONSTRAINT requisito_rubro_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.ruta
    ADD CONSTRAINT ruta_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.solicitud_documento
    ADD CONSTRAINT solicitud_documento_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.solicitud_evento
    ADD CONSTRAINT solicitud_evento_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.solicitud
    ADD CONSTRAINT solicitud_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.tipo_documento
    ADD CONSTRAINT tipo_documento_pkey PRIMARY KEY (id);
ALTER TABLE ONLY public.agente_municipal
    ADD CONSTRAINT uq_agente_credencial_codigo UNIQUE (credencial_codigo);
ALTER TABLE ONLY public.calle
    ADD CONSTRAINT uq_calle_nombre_cardinal UNIQUE (nombre_normalizado, cardinal);
ALTER TABLE ONLY public.decreto
    ADD CONSTRAINT uq_decreto_anio_numero UNIQUE (anio, numero);
ALTER TABLE ONLY public.relevamiento_foto
    ADD CONSTRAINT uq_relevamiento_foto UNIQUE (clave_relevamiento, tipo);
CREATE INDEX ix_calle_nombre_canonico ON public.calle USING btree (nombre_canonico);
CREATE INDEX ix_calle_variante_id_calle ON public.calle_variante USING btree (id_calle);
CREATE INDEX ix_calle_variante_impacto ON public.calle_variante USING btree (impacto);
CREATE UNIQUE INDEX ix_calle_variante_normalizada ON public.calle_variante USING btree (variante_normalizada);
CREATE INDEX ix_decreto_anio ON public.decreto USING btree (anio);
CREATE INDEX ix_decreto_hab ON public.decreto USING btree (id_habilitacion);
CREATE UNIQUE INDEX ix_habilitacion_codigo ON public.habilitacion USING btree (codigo_verificacion);
CREATE INDEX ix_habilitacion_emitida ON public.habilitacion USING btree (emitida_en);
CREATE INDEX ix_habilitacion_estado ON public.habilitacion USING btree (estado);
CREATE INDEX ix_habilitacion_evento_hab ON public.habilitacion_evento USING btree (id_habilitacion);
CREATE INDEX ix_habilitacion_inscripcion ON public.habilitacion USING btree (inscripcion);
CREATE INDEX ix_habilitacion_vence ON public.habilitacion USING btree (vence_el);
CREATE INDEX ix_item_checklist_activo ON public.item_checklist USING btree (activo);
CREATE INDEX ix_item_checklist_orden ON public.item_checklist USING btree (orden);
CREATE INDEX ix_padron_comercio_estado_cruce ON public.padron_comercio USING btree (estado_cruce);
CREATE INDEX ix_padron_comercio_id_comercio ON public.padron_comercio USING btree (id_comercio);
CREATE INDEX ix_padron_comercio_id_prospecto ON public.padron_comercio USING btree (id_prospecto);
CREATE UNIQUE INDEX ix_padron_comercio_inscripcion ON public.padron_comercio USING btree (inscripcion);
CREATE INDEX ix_padron_comercio_localidad ON public.padron_comercio USING btree (localidad);
CREATE INDEX ix_padron_comercio_posible_nuevo ON public.padron_comercio USING btree (posible_nuevo);
CREATE INDEX ix_padron_comercio_revisar_domicilio ON public.padron_comercio USING btree (revisar_domicilio);
CREATE INDEX ix_padron_comercio_rubro ON public.padron_comercio USING btree (rubro);
CREATE INDEX ix_parada_ruta_id_prospecto ON public.parada_ruta USING btree (id_prospecto);
CREATE INDEX ix_parada_ruta_ruta ON public.parada_ruta USING btree (id_ruta);
CREATE UNIQUE INDEX ix_persona_cuil_hash ON public.persona USING btree (cuil_hash);
CREATE UNIQUE INDEX ix_persona_dni_hash ON public.persona USING btree (dni_hash);
CREATE INDEX ix_reclamo_area_id ON public.reclamo USING btree (area_id);
CREATE INDEX ix_reclamo_canal ON public.reclamo USING btree (canal);
CREATE UNIQUE INDEX ix_reclamo_codigo ON public.reclamo USING btree (codigo);
CREATE INDEX ix_reclamo_creado_en ON public.reclamo USING btree (creado_en);
CREATE INDEX ix_reclamo_estado ON public.reclamo USING btree (estado);
CREATE INDEX ix_reclamo_expediente ON public.reclamo USING btree (expediente);
CREATE INDEX ix_reclamo_id_comercio ON public.reclamo USING btree (id_comercio);
CREATE UNIQUE INDEX ix_reclamo_numero_seguimiento ON public.reclamo USING btree (numero_seguimiento);
CREATE INDEX ix_reclamo_tipo ON public.reclamo USING btree (tipo);
CREATE INDEX ix_reclamo_tomada_por ON public.reclamo USING btree (tomada_por);
CREATE UNIQUE INDEX ix_relevamiento_clave ON public.relevamiento USING btree (clave_idempotencia);
CREATE INDEX ix_relevamiento_comercio ON public.relevamiento USING btree (id_comercio_padron);
CREATE INDEX ix_relevamiento_foto_clave ON public.relevamiento_foto USING btree (clave_relevamiento);
CREATE INDEX ix_relevamiento_inscripcion ON public.relevamiento USING btree (inscripcion);
CREATE INDEX ix_relevamiento_inspector ON public.relevamiento USING btree (id_inspector);
CREATE INDEX ix_requisito_rubro_activo ON public.requisito_rubro USING btree (activo);
CREATE INDEX ix_requisito_rubro_rubro ON public.requisito_rubro USING btree (rubro);
CREATE INDEX ix_ruta_estado ON public.ruta USING btree (estado);
CREATE INDEX ix_ruta_fecha ON public.ruta USING btree (fecha);
CREATE INDEX ix_ruta_inspector ON public.ruta USING btree (id_inspector);
CREATE INDEX ix_ruta_inspector_fecha_tipo ON public.ruta USING btree (id_inspector, fecha, tipo);
CREATE INDEX ix_ruta_tipo ON public.ruta USING btree (tipo);
CREATE UNIQUE INDEX ix_solicitud_codigo ON public.solicitud USING btree (codigo);
CREATE INDEX ix_solicitud_creado_en ON public.solicitud USING btree (creado_en);
CREATE INDEX ix_solicitud_documento_solicitud ON public.solicitud_documento USING btree (id_solicitud);
CREATE INDEX ix_solicitud_estado ON public.solicitud USING btree (estado);
CREATE INDEX ix_solicitud_evento_creado_en ON public.solicitud_evento USING btree (creado_en);
CREATE INDEX ix_solicitud_evento_solicitud ON public.solicitud_evento USING btree (id_solicitud);
CREATE INDEX ix_solicitud_tomada_por ON public.solicitud USING btree (tomada_por);
CREATE INDEX ix_tipo_documento_activo ON public.tipo_documento USING btree (activo);
CREATE INDEX ix_tipo_documento_orden ON public.tipo_documento USING btree (orden);
