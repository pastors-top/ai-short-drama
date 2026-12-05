CREATE TABLE projects(id UUID PRIMARY KEY);
CREATE TABLE novels(id UUID PRIMARY KEY, project_id UUID REFERENCES projects(id));
CREATE TABLE characters(id UUID PRIMARY KEY, novel_id UUID REFERENCES novels(id));
CREATE TABLE scripts(id UUID PRIMARY KEY, project_id UUID REFERENCES projects(id));
CREATE TABLE episodes(id UUID PRIMARY KEY, script_id UUID REFERENCES scripts(id));
CREATE TABLE scenes(id UUID PRIMARY KEY, episode_id UUID REFERENCES episodes(id));
