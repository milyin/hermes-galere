# Galère

[English](README.md) · **Français** · [Русский](README.ru.md)

**Une équipe de développement logiciel autonome pour [Hermes Agent](https://github.com/NousResearch/hermes-agent).**

Vous fixez les objectifs du projet. Galère planifie le travail, répartit les tâches et veille à ce que chaque modification fasse l’objet d’une revue indépendante. Vous décidez quelles modifications intégrer.

> Galère est en cours de conception. Il n’y a pas encore de plugin à installer.

## Du ticket à la pull request

Imaginons qu’un utilisateur ouvre un ticket sur GitHub.

> Si je me trompe en saisissant le nom du modèle pendant l’installation, j’aimerais pouvoir le corriger sans perdre mes réponses précédentes.

1. **L’architecte** évalue la demande au regard des objectifs du projet et lui attribue une priorité.
2. **Le coordinateur** crée une fiche liée au ticket, vérifie les dépendances et confie la tâche à un développeur.
3. **Le développeur** reproduit le problème, corrige le programme d’installation et ouvre une pull request avec les résultats des tests.
4. **Le relecteur** teste la version exacte du code proposée dans la pull request. Il saisit un nom incorrect, le corrige et vérifie que les réponses précédentes ont bien été conservées. Si le test échoue, la même fiche revient au développeur initial.

Si le travail est bloqué, le coordinateur en cherche la cause et tente de résoudre le problème. Quand une décision vous revient, il vous explique ce qui bloque et vous pose une question précise.

## Galère dans Hermes

Galère reprend la démarche de [Hermes Kanban Workflow](https://github.com/milyin/hermes-kanban-workflow). Elle gérera ses propres fiches sans dépendre d’Hermes Kanban. Chaque fiche indique à qui la tâche est confiée, de quelles autres tâches elle dépend et où elle en est. Les exigences, les échanges techniques et les conclusions des revues restent dans les tickets, les pull requests et les documents liés.

Nous prévoyons d’utiliser le système d’installation de plugins d’Hermes, d’intégrer une page à la Webapp d’Hermes et de proposer Galère au [catalogue de plugins de Nous Research](https://github.com/NousResearch/hermes-agent/tree/main/plugin-catalog).

## Pourquoi « Galère » ?

Une galère, c’est un navire à rames. Et quand il faut recommencer toute une installation pour une faute de frappe, on s’exclame volontiers « Quelle galère ! ». Chez les développeurs russophones, « галера » est un surnom ironique donné aux sociétés de sous-traitance informatique.

*Laissez Galère gérer.*
