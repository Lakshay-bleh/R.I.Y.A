from jarvis.packages import environments


class EnvironmentManager:

    def create(self, name):
        return environments.create_environment(
            name
        )

    def delete(
        self,
        name,
        force=False,
    ):
        return environments.delete_environment(
            name,
            force=force,
        )

    def open(self, name):
        return environments.open_environment(
            name
        )

    def close(self):
        return environments.close_environment()

    def current(self):
        return environments.get_current_environment()

    def list(self):
        return environments.list_environments()

    def info(self, name=None):
        return environments.get_environment_info(
            name
        )

    def exists(self, name):
        return environments.environment_exists(
            name
        )

    def paths(self, name=None):
        return environments.get_environment_paths(
            name
        )